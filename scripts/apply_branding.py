#!/usr/bin/env python3
"""Aplica el branding de Fontis sobre el árbol de código de RustDesk.

Lee branding/branding.env y parchea el código clonado en ./rustdesk:
  - Servidor ID/Rendezvous y clave pública embebidos (config.rs)
  - Nombre visible de la aplicación (config.rs, Runner.rc, Info.plist, .desktop)
  - Bloqueo opcional del servidor en ajustes (OVERWRITE_SETTINGS)
  - Iconos y logo de cabecera (requiere Pillow para generar tamaños)

El script es idempotente: se puede ejecutar tantas veces como se quiera.
Falla en voz alta si un patrón esperado no aparece exactamente una vez
(señal de que la versión upstream cambió y hay que revisar el parche).

Uso:
    python scripts/apply_branding.py [--allow-placeholders] [--skip-icons]
"""

import argparse
import re
import sys
from pathlib import Path

import os

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Override opcional del árbol de código (para actualizar a una versión nueva
# en un directorio aparte): FONTIS_SRC=/ruta/al/clon
# Dos disposiciones por defecto: proyecto local (fuente en ./rustdesk) o
# ejecución dentro del propio fork (fuente en la raíz del repo).
if os.environ.get("FONTIS_SRC"):
    SRC = Path(os.environ["FONTIS_SRC"]).resolve()
else:
    SRC = PROJECT_ROOT / "rustdesk"
    if not SRC.exists() and (PROJECT_ROOT / "libs" / "hbb_common").exists():
        SRC = PROJECT_ROOT
BRANDING_DIR = PROJECT_ROOT / "branding"
ENV_FILE = BRANDING_DIR / "branding.env"
ICONS_DIR = BRANDING_DIR / "icons"

CONFIG_RS = SRC / "libs" / "hbb_common" / "src" / "config.rs"
RUNNER_RC = SRC / "flutter" / "windows" / "runner" / "Runner.rc"
INFO_PLIST = SRC / "flutter" / "macos" / "Runner" / "Info.plist"
DESKTOP_FILES = [SRC / "res" / "rustdesk.desktop", SRC / "res" / "rustdesk-link.desktop"]
PORTABLE_TOML = SRC / "libs" / "portable" / "Cargo.toml"
MSI_PREPROCESS = SRC / "res" / "msi" / "preprocess.py"
FLUTTER_BUILD_YML = SRC / ".github" / "workflows" / "flutter-build.yml"
WINDOWS_RS = SRC / "src" / "platform" / "windows.rs"
LINUX_RS = SRC / "src" / "platform" / "linux.rs"
MACOS_RS = SRC / "src" / "platform" / "macos.rs"
PLATFORM_MOD_RS = SRC / "src" / "platform" / "mod.rs"
CONNECTION_RS = SRC / "src" / "server" / "connection.rs"
LANG_DIR = SRC / "src" / "lang"
INPUT_SERVICE_RS = SRC / "src" / "server" / "input_service.rs"
LINUX_SERVICE = SRC / "res" / "rustdesk.service"
MACOS_XCCONFIG = SRC / "flutter" / "macos" / "Runner" / "Configs" / "AppInfo.xcconfig"
BUILD_PY = SRC / "build.py"
MACOS_PBXPROJ = SRC / "flutter" / "macos" / "Runner.xcodeproj" / "project.pbxproj"
MACOS_XCSCHEME = (
    SRC / "flutter" / "macos" / "Runner.xcodeproj" / "xcshareddata"
    / "xcschemes" / "Runner.xcscheme"
)

applied = []


def rel(path: Path) -> str:
    """Ruta corta para los mensajes; tolera FONTIS_SRC fuera del proyecto."""
    for base in (PROJECT_ROOT, SRC):
        try:
            return str(path.relative_to(base))
        except ValueError:
            continue
    return str(path)
warnings = []


def fail(msg: str) -> None:
    print(f"\n[ERROR] {msg}", file=sys.stderr)
    sys.exit(1)


def load_env(path: Path) -> dict:
    if not path.exists():
        fail(f"No existe {path}")
    env = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip()
    return env


def patch(path: Path, pattern: str, replacement: str, desc: str, count: int = 1,
          flags: int = 0) -> None:
    """Reemplaza `pattern` por `replacement`; exige exactamente `count` coincidencias.

    count=0 significa "todas las que haya, mínimo una".
    """
    if not path.exists():
        fail(f"{desc}: no existe {path}")
    text = path.read_text(encoding="utf-8")
    new_text, n = re.subn(pattern, replacement, text, flags=flags)
    expected = "≥1" if count == 0 else str(count)
    if (count == 0 and n < 1) or (count > 0 and n != count):
        fail(
            f"{desc}: se esperaban {expected} coincidencias y hubo {n} en {path}.\n"
            f"  Patrón: {pattern}\n"
            f"  Es probable que la versión upstream haya cambiado; revisa el parche."
        )
    if new_text != text:
        path.write_text(new_text, encoding="utf-8")
        applied.append(f"{desc}  ->  {rel(path)}")
    else:
        applied.append(f"{desc}  (ya aplicado)")


def rust_str(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


# ----------------------------------------------------------------------------
# Parches de código
# ----------------------------------------------------------------------------

def patch_server(env: dict) -> None:
    host = env["RENDEZVOUS_SERVER"]
    key = env["RS_PUB_KEY"]
    patch(
        CONFIG_RS,
        r'pub const RENDEZVOUS_SERVERS: &\[&str\] = &\[[^\]]*\];',
        f'pub const RENDEZVOUS_SERVERS: &[&str] = &["{rust_str(host)}"];',
        "Servidor rendezvous embebido",
    )
    patch(
        CONFIG_RS,
        r'pub const RS_PUB_KEY: &str = "[^"]*";',
        f'pub const RS_PUB_KEY: &str = "{rust_str(key)}";',
        "Clave pública embebida",
    )


def patch_app_name(env: dict) -> None:
    app_name = env["APP_NAME"]
    patch(
        CONFIG_RS,
        r'pub static ref APP_NAME: RwLock<String> = RwLock::new\("[^"]*"\.to_owned\(\)\);',
        f'pub static ref APP_NAME: RwLock<String> = RwLock::new("{rust_str(app_name)}".to_owned());',
        "Nombre de aplicación (núcleo)",
    )

    # Metadatos del ejecutable de Windows
    company = env.get("COMPANY", app_name)
    patch(RUNNER_RC, r'(VALUE "CompanyName", )"[^"]*"',
          rf'\1"{company}"', "Metadatos exe Windows: CompanyName")
    patch(RUNNER_RC, r'(VALUE "FileDescription", )"[^"]*"',
          rf'\1"{app_name}"', "Metadatos exe Windows: FileDescription")
    patch(RUNNER_RC, r'(VALUE "ProductName", )"[^"]*"',
          rf'\1"{app_name}"', "Metadatos exe Windows: ProductName")

    # Nombre visible en macOS (sin renombrar el bundle, que rompería el CI)
    plist_text = INFO_PLIST.read_text(encoding="utf-8")
    if "CFBundleDisplayName" in plist_text:
        patch(
            INFO_PLIST,
            r'(<key>CFBundleDisplayName</key>\s*<string>)[^<]*(</string>)',
            rf'\g<1>{app_name}\g<2>',
            "Nombre visible macOS (CFBundleDisplayName)",
        )
    else:
        patch(
            INFO_PLIST,
            r'(\t<key>CFBundleName</key>)',
            f'\t<key>CFBundleDisplayName</key>\n\t<string>{app_name}</string>\n\\1',
            "Nombre visible macOS (CFBundleDisplayName)",
        )

    # Entradas de menú en Linux
    for desktop in DESKTOP_FILES:
        patch(desktop, r'^Name=.*$', f'Name={app_name}',
              f"Nombre visible Linux ({desktop.name})", count=0, flags=re.MULTILINE)


GITIGNORE_BLOCK = """
# Fontis: el `*png` de arriba ignora cualquier PNG nuevo; los assets de
# marca deben versionarse para que el fork sea autocontenido y los builds
# de CI incluyan el logo/icono dentro de la app.
!branding/icons/*.png
!flutter/assets/icon.png
!flutter/assets/logo.png
!flutter/assets/logo_light.png
!flutter/assets/logo_dark.png
"""


def patch_gitignore(env: dict) -> None:
    gitignore = SRC / ".gitignore"
    text = gitignore.read_text(encoding="utf-8")
    if "!branding/icons/*.png" in text:
        applied.append(".gitignore: excepciones de assets  (ya aplicado)")
        return
    gitignore.write_text(text.rstrip("\n") + "\n" + GITIGNORE_BLOCK, encoding="utf-8")
    applied.append(".gitignore: excepciones para assets de marca (el *png los ignoraba)")


def patch_readme_header(env: dict) -> None:
    """Cabecera del README del fork: logo Fontis en lugar del de RustDesk."""
    app_name = env["APP_NAME"]
    logo_name = env.get("LOGO_FILE", "logo_fontis_primary.png")
    patch(
        SRC / "README.md",
        r'<img src="[^"]*" alt="(?:RustDesk - Your remote desktop|' + re.escape(app_name) + r')">',
        f'<img src="branding/icons/{logo_name}" alt="{app_name}">',
        "README del fork: logo de cabecera",
    )


def patch_readme_urls(env: dict) -> None:
    """URLs del README que apuntan a rustdesk/rustdesk -> repo del fork.

    Se conservan a propósito: la wiki (el fork no tiene), los vídeos de
    `assets/` (URLs globales de GitHub) y los repos del servidor
    (rustdesk-server, rustdesk-server-demo).
    """
    repo = env.get("REPO_URL", "").rstrip("/")
    if not repo:
        warnings.append("Sin REPO_URL en branding.env: URLs del README no cambiadas.")
        return
    readme = SRC / "README.md"
    text = readme.read_text(encoding="utf-8")
    total = 0
    for pattern, replacement in [
        (r'https://github\.com/rustdesk/rustdesk/tree/master/', f'{repo}/tree/main/'),
        (r'https://github\.com/rustdesk/rustdesk/blob/master/', f'{repo}/blob/main/'),
        (r'https://github\.com/rustdesk/rustdesk/releases/tag/nightly', f'{repo}/releases'),
        (r'https://github\.com/rustdesk/rustdesk/releases(?![\w/-])', f'{repo}/releases'),
        (r'https://github\.com/rustdesk/rustdesk(?![\w/-])', repo),
    ]:
        text, n = re.subn(pattern, replacement, text)
        total += n
    if total:
        readme.write_text(text, encoding="utf-8")
        applied.append(f"README del fork: {total} URLs -> repo Fontis")
    else:
        applied.append("README del fork: URLs  (ya aplicado)")


def patch_readme_cleanup(env: dict) -> None:
    """Quita del README del fork secciones de la comunidad RustDesk:
    índice de traducciones, "Chat with us" y badges de F-Droid/Flathub."""
    readme = SRC / "README.md"
    text = readme.read_text(encoding="utf-8")
    total = 0
    for pattern in [
        # Índice de traducciones dentro de la cabecera
        r'^\s*\[<a href="docs/README-[A-Z]{2,4}\.md">.*<br>\n',
        # Petición de ayuda con traducciones
        r'^\s*<b>We need your help to translate.*</b>\n',
        # Línea de redes sociales
        r'^Chat with us: .*\n+',
        # Badges de tiendas (F-Droid / Flathub)
        r'\[<img src="https://f-droid\.org/[^\]]*\]\([^)]*\)\n?',
        r'\[<img src="https://flathub\.org/[^\]]*\]\([^)]*\)\n?',
    ]:
        text, n = re.subn(pattern, "", text, flags=re.MULTILINE)
        total += n
    if total:
        readme.write_text(text, encoding="utf-8")
        applied.append(f"README del fork: {total} secciones de comunidad eliminadas")
    else:
        applied.append("README del fork: limpieza de secciones  (ya aplicado)")


def patch_windows_packaging(env: dict) -> None:
    """Empaquetado Windows: exe portable exterior y paquete MSI."""
    app_name = env["APP_NAME"]
    company = env.get("COMPANY", app_name)
    copyright_line = f"Copyright © {company}. All rights reserved."

    # Metadatos del empaquetador portable (el .exe autoextraíble que se descarga)
    patch(PORTABLE_TOML, r'(^description = )"[^"]*"',
          rf'\1"{app_name}"', "Portable: description", flags=re.MULTILINE)
    patch(PORTABLE_TOML, r'(^ProductName = )"[^"]*"',
          rf'\1"{app_name}"', "Portable: ProductName", flags=re.MULTILINE)
    patch(PORTABLE_TOML, r'(^FileDescription = )"[^"]*"',
          rf'\1"{app_name}"', "Portable: FileDescription", flags=re.MULTILINE)
    patch(PORTABLE_TOML, r'(^LegalCopyright = )"[^"]*"',
          rf'\1"{copyright_line}"', "Portable: LegalCopyright", flags=re.MULTILINE)

    # Copyright del ejecutable interior (Runner.rc)
    patch(RUNNER_RC, r'(VALUE "LegalCopyright", )"[^"]*"',
          rf'\1"{copyright_line}"', "Metadatos exe Windows: LegalCopyright")

    # preprocess.py ejecuta el exe sin comillas; con nombre con espacio se rompe
    patch(
        MSI_PREPROCESS,
        r'f"\{dist_app\} \{args\}"|f\'"\{dist_app\}" \{args\}\'',
        "f'\"{dist_app}\" {args}'",
        "MSI: rutas con espacios en preprocess.py",
    )

    # El job de Windows genera el MSI con el nombre y fabricante de la marca.
    # El MSI exige que el exe del dist se llame <app_name>.exe, así que se
    # renombra justo antes (el exe portable ya se empaquetó en un paso anterior).
    patch(
        FLUTTER_BUILD_YML,
        r'(?:          Move-Item [^\n]*\n)?          python preprocess\.py --arp -d \.\./\.\./rustdesk[^\n]*',
        f'          Move-Item ../../rustdesk/rustdesk.exe "../../rustdesk/{app_name}.exe"\n'
        f'          python preprocess.py --arp -d ../../rustdesk --app-name "{app_name}" -m "{company}"',
        "MSI: nombre de producto y fabricante en el CI",
    )
    # 1.5.0+: el paso "Build pre-built MSI template" copia el dist y espera
    # rustdesk.exe, pero el paso "Build msi" anterior ya lo renombro a <app_name>.exe.
    text = FLUTTER_BUILD_YML.read_text(encoding="utf-8")
    old_tpl = "mv ./rustdesk-msi-template/rustdesk.exe ./rustdesk-msi-template/RDAPPNAM.exe"
    new_tpl = f'mv "./rustdesk-msi-template/{app_name}.exe" ./rustdesk-msi-template/RDAPPNAM.exe'
    if new_tpl in text:
        applied.append("MSI template: exe renombrado  (ya aplicado)")
    elif old_tpl in text:
        patch(FLUTTER_BUILD_YML, re.escape(old_tpl), new_tpl, "MSI template: exe renombrado")


def patch_service_recovery(env: dict) -> None:
    """Auto-reinicio del servicio Linux ante fallo (Restart=always).

    El servicio ya arranca en el boot (WantedBy=multi-user) y persiste aunque se
    cierre la GUI. Se añade recuperación ante crash. macOS ya tiene KeepAlive;
    Windows se cubre por el script de despliegue (sc failure).
    """
    if "Restart=always" in LINUX_SERVICE.read_text(encoding="utf-8"):
        applied.append("Linux: Restart=always en el servicio  (ya aplicado)")
        return
    patch(
        LINUX_SERVICE,
        r'TimeoutStopSec=30\n',
        "TimeoutStopSec=30\nRestart=always\nRestartSec=2\n",
        "Linux: Restart=always en rustdesk.service",
    )


def patch_linux_app_id(env: dict) -> None:
    """Linux: usa 'rustdesk' como identificador interno en vez de app_name.

    El runtime construye nombres de proceso, unidad systemd, `.desktop`, rutas
    `/etc/<id>/` y comandos de bandeja a partir de `get_app_name().to_lowercase()`.
    Con un app_name con espacio ('fontis remote') esos comandos se parten y el
    servicio desatendido / la bandeja fallan. El empaquetado Linux (build.py)
    instala todo como 'rustdesk' y NO se renombra, así que el identificador
    interno correcto es 'rustdesk' (idéntico al comportamiento upstream). El
    nombre visible sigue siendo APP_NAME vía get_app_name() sin lowercase.
    """
    text = LINUX_RS.read_text(encoding="utf-8")
    expr = "crate::get_app_name().to_lowercase()"
    old_flatpak = (
        '                let app_name = crate::get_app_name();\n'
        '                format!("com.{}.{}.desktop", app_name.to_lowercase(), app_name)'
    )
    new_flatpak = '                "com.rustdesk.RustDesk.desktop".to_owned()'
    changed = False
    if expr in text:
        text = text.replace(expr, '"rustdesk".to_owned()')
        changed = True
    if old_flatpak in text:
        text = text.replace(old_flatpak, new_flatpak)
        changed = True
    if changed:
        LINUX_RS.write_text(text, encoding="utf-8")
        applied.append("Linux: identificador interno fijado a 'rustdesk'")
    else:
        applied.append("Linux: identificador interno  (ya aplicado)")


def patch_windows_install_rename(env: dict) -> None:
    """Arregla el instalador GUI (install_me) para que renombre el exe.

    install_me copia el binario (rustdesk.exe) pero, a diferencia del path del
    MSI, NO llamaba a rename_exe_cmd. Con un app_name distinto de 'rustdesk' el
    exe quedaba como rustdesk.exe mientras los accesos directos, el
    desinstalador y el registro apuntaban a '<AppName>.exe' (inexistente).
    Se inserta {rename_exe} tras {copy_exe}, igual que el path del MSI.
    """
    text = WINDOWS_RS.read_text(encoding="utf-8")
    if "{copy_exe}\n{rename_exe}\nreg add " in text:
        applied.append("Windows install_me: rename del exe  (ya aplicado)")
        return
    patch(
        WINDOWS_RS,
        re.escape("{copy_exe}\nreg add {subkey} /f"),
        "{copy_exe}\n{rename_exe}\nreg add {subkey} /f",
        "Windows install_me: insertar {rename_exe} en el script",
    )
    patch(
        WINDOWS_RS,
        re.escape("        copy_exe = copy_exe_cmd(&src_exe, &exe, &path)?,\n"
                  "        import_config = get_import_config(&exe),"),
        "        copy_exe = copy_exe_cmd(&src_exe, &exe, &path)?,\n"
        "        rename_exe = rename_exe_cmd(&src_exe, &path)?,\n"
        "        import_config = get_import_config(&exe),",
        "Windows install_me: arg rename_exe",
    )


def patch_windows_app_name_space(env: dict) -> None:
    """Permite instalar y desinstalar desde el .exe con un APP_NAME con espacio.

    Desde 1.5.0 upstream rechaza el espacio porque sus scripts usan el nombre sin
    comillas en `sc`, `taskkill` y `reg`. Se ponen las comillas y se admite el
    espacio, solo en Windows. Los recuentos son exactos a propósito: si upstream
    añade un comando sin comillas, el parche falla y hay que revisarlo.
    """
    if "(cfg!(windows) && byte == b' ')" in PLATFORM_MOD_RS.read_text(encoding="utf-8"):
        applied.append("Windows: nombre con espacio en el instalador .exe  (ya aplicado)")
        return
    q = r'\\"'
    for pattern, new, count, desc in (
        (r"taskkill /F /IM \{app_name\}\.exe\{filter\}",
         f"taskkill /F /IM {q}{{app_name}}.exe{q}{{filter}}", 4, "taskkill"),
        (r"sc (stop|delete|create|start) \{app_name\}",
         rf"sc \1 {q}{{app_name}}{q}", 11, "sc"),
        (r'format!\("sc start \{\}", &app_name\)',
         f'format!("sc start {q}{{}}{q}", &app_name)', 1, "sc start tras actualizar"),
        (r"reg (add|delete) \{subkey\}",
         rf"reg \1 {q}{{subkey}}{q}", 22, "reg {subkey}"),
        (r'"reg add \{\} /f /v', f'"reg add {q}{{}}{q} /f /v', 2, "reg {}"),
        (r"reg (add|delete) (HKEY_CLASSES_ROOT\\\\\.?\{ext\}[^ ]*)",
         rf"reg \1 {q}\2{q}", 20, "reg HKEY_CLASSES_ROOT"),
    ):
        patch(WINDOWS_RS, pattern, new, f"Windows: comillas en {desc}", count)
    patch(
        PLATFORM_MOD_RS,
        re.escape(
            "        || !bytes.all(|byte| byte.is_ascii_alphanumeric() || byte == b'-' || byte == b'_')\n"
        ),
        "        || app_name.ends_with(' ')\n"
        "        || !bytes.all(|byte| {\n"
        "            byte.is_ascii_alphanumeric()\n"
        "                || byte == b'-'\n"
        "                || byte == b'_'\n"
        "                || (cfg!(windows) && byte == b' ')\n"
        "        })\n",
        "Windows: admitir el espacio en el nombre",
    )
    patch(
        PLATFORM_MOD_RS,
        re.escape('["", "Rust.Desk", "Rust Desk", "RüstDesk", "RustDesk;touch"]'),
        '["", "Rust.Desk", " RustDesk", "RustDesk ", "RüstDesk", "RustDesk;touch"]',
        "Windows: test del nombre (1/2)",
    )
    patch(
        PLATFORM_MOD_RS,
        re.escape('        assert!(validate_install_app_name("-RustDesk").is_err());\n'),
        '        assert!(validate_install_app_name("-RustDesk").is_err());\n\n'
        '        assert_eq!(validate_install_app_name("Rust Desk").is_ok(), cfg!(windows));\n',
        "Windows: test del nombre (2/2)",
    )


JOINED_TITLE = "Another user connected to this device"
JOINED_LANGS = {
    "es": "Otra persona se ha conectado a este equipo",
    "de": "Eine weitere Person hat sich mit diesem Gerät verbunden",
}
JOINED_FN = '''
/// Warns the other users connected to this device, once each, that `joined` is connecting.
fn announce_to_other_users(joined: &SessionKey) {
    if let Some(session) = SESSIONS.lock().unwrap().get_mut(joined) {
        // A dropped link reconnects within SESSION_TIMEOUT: do not warn again.
        if std::mem::replace(&mut session.announced, true) {
            return;
        }
    }
    let conns = AUTHED_CONNS.lock().unwrap();
    // The same user opening another window.
    if conns.iter().any(|c| c.session_key.peer_id == joined.peer_id) {
        return;
    }
    let name: String = joined.name.chars().take(64).collect();
    let mut msg = Message::new();
    msg.set_message_box(MessageBox {
        msgtype: "custom-nook-nocancel-hasclose".to_owned(),
        title: "@TITLE@".to_owned(),
        text: format!("{} ({})", name, joined.peer_id),
        ..Default::default()
    });
    let Ok(bytes) = msg.write_to_bytes() else {
        return;
    };
    let mut warned = std::collections::HashSet::new();
    for conn in conns.iter() {
        // Port forwards have no window to show the message in.
        if conn.conn_type != AuthConnType::PortForward && warned.insert(&conn.session_key.peer_id) {
            allow_err!(conn.sender.send(ipc::Data::RawMessage(bytes.clone())));
        }
    }
}
'''.replace("@TITLE@", JOINED_TITLE)
JOINED_TEST = '''
    #[test]
    fn other_users_are_warned_once_when_someone_joins() {
        let key = |peer_id: &str, session_id| SessionKey {
            peer_id: peer_id.to_owned(),
            name: format!("name-{peer_id}"),
            session_id,
        };
        let connect = |conn_id, peer_id, conn_type| {
            let (sender, receiver) = mpsc::unbounded_channel();
            AUTHED_CONNS.lock().unwrap().push(AuthedConn {
                conn_id,
                conn_type,
                session_key: key(peer_id, conn_id as u64),
                sender,
                printer: false,
            });
            receiver
        };
        let mut remote = connect(-1, "joined-a", AuthConnType::Remote);
        let mut files = connect(-2, "joined-a", AuthConnType::FileTransfer);
        let mut tunnel = connect(-3, "joined-b", AuthConnType::PortForward);
        let mut terminal = connect(-4, "joined-c", AuthConnType::Terminal);

        let newcomer = key("joined-d", 1);
        raii::AuthedConnID::update_or_insert_session(newcomer.clone(), None, None);
        announce_to_other_users(&newcomer);
        for receiver in [&mut remote, &mut terminal] {
            let Ok(ipc::Data::RawMessage(bytes)) = receiver.try_recv() else {
                panic!("not warned");
            };
            let msg = Message::parse_from_bytes(&bytes).unwrap();
            assert_eq!(msg.message_box().text, "name-joined-d (joined-d)");
        }

        announce_to_other_users(&newcomer); // reconnects
        announce_to_other_users(&key("joined-a", 2)); // opens another window
        for receiver in [&mut remote, &mut files, &mut tunnel, &mut terminal] {
            assert!(receiver.try_recv().is_err());
        }
        SESSIONS.lock().unwrap().remove(&newcomer);
        AUTHED_CONNS.lock().unwrap().retain(|c| c.conn_id >= 0);
    }
'''


def patch_joined_notice(env: dict) -> None:
    """Aviso a quien ya está conectado cuando otra persona entra en el mismo equipo.

    Lo envía el equipo controlado como MessageBox, que los clientes anteriores ya
    saben mostrar: solo hace falta actualizar el equipo controlado (y el que mira,
    para verlo traducido).
    """
    if JOINED_FN in CONNECTION_RS.read_text(encoding="utf-8"):
        applied.append("Aviso de otra persona conectada  (ya aplicado)")
        return
    for old, new in (
        ("    random_password: String,\n    tfa: bool,\n}\n",
         "    random_password: String,\n    tfa: bool,\n    announced: bool,\n}\n"),
        ("                        tfa: tfa.unwrap_or_default(),\n",
         "                        tfa: tfa.unwrap_or_default(),\n"
         "                        announced: false,\n"),
        ("                        tfa: true,\n",
         "                        tfa: true,\n                        announced: false,\n"),
        ("        self.authed_conn_id = Some(self::raii::AuthedConnID::new(\n",
         "        announce_to_other_users(&self.session_key());\n"
         "        self.authed_conn_id = Some(self::raii::AuthedConnID::new(\n"),
        ("                Some(data) = rx_from_authed.recv() => {\n                    match data {\n",
         "                Some(data) = rx_from_authed.recv() => {\n                    match data {\n"
         "                        ipc::Data::RawMessage(bytes) => {\n"
         "                            allow_err!(conn.stream.send_raw(bytes).await);\n"
         "                        }\n"),
        ("    pub printer: bool,\n}\n", "    pub printer: bool,\n}\n" + JOINED_FN),
        ("\n    #[test]\n    fn login_scope_latches_session_scope_across_login_retries() {\n",
         JOINED_TEST + "\n    #[test]\n"
         "    fn login_scope_latches_session_scope_across_login_retries() {\n"),
    ):
        patch(CONNECTION_RS, re.escape(old), new.replace("\\", "\\\\"),
              "Aviso de otra persona conectada")
    for lang, text in JOINED_LANGS.items():
        patch(LANG_DIR / f"{lang}.rs", re.escape("    ].iter().cloned().collect();\n"),
              f'        ("{JOINED_TITLE}", "{text}"),\n    ].iter().cloned().collect();\n',
              f"Aviso de otra persona conectada: {lang}")


def patch_remove_armv7_sciter(env: dict) -> None:
    """Quita el target armv7 del job build-rustdesk-linux-sciter.

    Es Linux ARM 32-bit con la UI Sciter (deprecada), que la flota no usa y que
    falla en el cross-build upstream (dependencia lazy_static/scrap). Se deja el
    resto (x86_64 sciter incluido).
    """
    armv7_block = (
        "\n          - {\n"
        "              arch: armv7,\n"
        "              target: armv7-unknown-linux-gnueabihf,\n"
        "              on: ubuntu-22.04-arm,\n"
        "              distro: ubuntu18.04-rustdesk,\n"
        "              deb_arch: armhf,\n"
        "              sciter_arch: arm32,\n"
        "              vcpkg-triplet: arm-linux,\n"
        "              extra_features: \",unix-file-copy-paste\",\n"
        "            }"
    )
    text = FLUTTER_BUILD_YML.read_text(encoding="utf-8")
    # La línea de la matriz, no solo el target: desde 1.5.5 también sale en una tabla de hashes.
    if "target: armv7-unknown-linux-gnueabihf," not in text:
        applied.append("CI: armv7-sciter ya quitado  (ya aplicado)")
        return
    if armv7_block not in text:
        fail("CI: bloque armv7-sciter no coincide (¿cambió upstream?)")
    FLUTTER_BUILD_YML.write_text(text.replace(armv7_block, "", 1), encoding="utf-8")
    applied.append("CI: quitado target armv7-sciter del job")


def patch_ci_triggers(env: dict) -> None:
    """Ajustes de CI del fork: permiso para crear Releases y menos disparadores.

    - flutter-tag.yml / flutter-nightly.yml: `permissions: contents: write`
      (necesario para publicar el Release si el default de la organización es
      solo-lectura).
    - flutter-nightly.yml: cron nocturno desactivado (no gastar minutos).
    - fdroid.yml: solo manual (no publicamos en F-Droid).
    """
    wf = SRC / ".github" / "workflows"
    tag_yml = wf / "flutter-tag.yml"
    nightly_yml = wf / "flutter-nightly.yml"
    fdroid_yml = wf / "fdroid.yml"

    def replace_once(path, old, new, desc):
        text = path.read_text(encoding="utf-8")
        if new in text:
            applied.append(f"{desc}  (ya aplicado)")
            return
        if old not in text:
            fail(f"{desc}: no se encontró el ancla en {path} (¿cambió upstream?)")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")
        applied.append(f"{desc}  ->  {rel(path)}")

    replace_once(
        tag_yml,
        "  run-flutter-tag-build:\n    uses: ./.github/workflows/flutter-build.yml",
        "  run-flutter-tag-build:\n    permissions:\n      contents: write\n"
        "    uses: ./.github/workflows/flutter-build.yml",
        "CI: permiso contents:write en flutter-tag",
    )
    replace_once(
        nightly_yml,
        "on:\n  schedule:\n    # schedule build every night\n    - cron: \"0 0 * * *\"\n"
        "  workflow_dispatch:\n\njobs:\n  run-flutter-nightly-build:\n"
        "    uses: ./.github/workflows/flutter-build.yml",
        "on:\n  # Fontis: cron nocturno desactivado para no gastar minutos de Actions.\n"
        "  workflow_dispatch:\n\njobs:\n  run-flutter-nightly-build:\n"
        "    permissions:\n      contents: write\n"
        "    uses: ./.github/workflows/flutter-build.yml",
        "CI: nightly sin cron + permiso contents:write",
    )
    replace_once(
        fdroid_yml,
        "on:\n  workflow_dispatch:\n  push:\n    tags:\n"
        "      - 'v[0-9]+.[0-9]+.[0-9]+'\n      - '[0-9]+.[0-9]+.[0-9]+'\n"
        "      - 'v[0-9]+.[0-9]+.[0-9]+-[0-9]+'\n      - '[0-9]+.[0-9]+.[0-9]+-[0-9]+'",
        "on:\n  # Fontis: solo manual; no publicamos en F-Droid.\n  workflow_dispatch:",
        "CI: fdroid solo manual",
    )


def patch_ci_resilience(env: dict) -> None:
    """Descarga del motor Flutter custom (Windows) con reintentos.

    El paso upstream usa un Invoke-WebRequest de una sola pasada; las descargas
    grandes desde github.com/rustdesk/engine fallan de forma intermitente
    ('response ended prematurely' / 'socket hang up') y tumban todo el build de
    Windows. Se envuelve en un bucle de reintentos.
    """
    marker = "reintento descarga engine"
    text = FLUTTER_BUILD_YML.read_text(encoding="utf-8")
    if marker in text:
        applied.append("CI: reintentos descarga engine Windows  (ya aplicado)")
        return
    old = (
        "          Invoke-WebRequest -Uri "
        "https://github.com/rustdesk/engine/releases/download/main/"
        "windows-x64-release.zip -OutFile windows-x64-release.zip"
    )
    new = (
        "          for ($i=1; $i -le 5; $i++) {\n"
        "            try { Invoke-WebRequest -Uri https://github.com/rustdesk/engine/"
        "releases/download/main/windows-x64-release.zip -OutFile windows-x64-release.zip; break }\n"
        "            catch { if ($i -eq 5) { throw }; "
        "Write-Host \"reintento descarga engine $i\"; Start-Sleep -Seconds 15 }\n"
        "          }"
    )
    patch(FLUTTER_BUILD_YML, re.escape(old), new,
          "CI: reintentos descarga engine Windows")


def patch_ci_sciter_toolchain(env: dict) -> None:
    """Backport upstream: toolchain i686 del job sciter Windows con --force-non-host.

    rustup reciente rechaza instalar un toolchain non-host
    (nightly-2023-10-13-i686-pc-windows-msvc en runner x86_64) vía
    dtolnay/rust-toolchain: 'may not be able to run on this system'. Upstream
    lo sustituyó por rustup directo con --force-non-host (visto 2026-10-11 en
    el build 1.4.9-4).
    """
    marker = "--force-non-host"
    text = FLUTTER_BUILD_YML.read_text(encoding="utf-8")
    if marker in text:
        applied.append("CI: toolchain sciter i686 con --force-non-host  (ya aplicado)")
        return
    old = (
        "      - name: Install Rust toolchain\n"
        "        uses: dtolnay/rust-toolchain@e97e2d8cc328f1b50210efc529dca0028893a2d9 # v1\n"
        "        with:\n"
        "          toolchain: nightly-2023-10-13-${{ matrix.job.target }} "
        "# must use nightly here, because of abi_thiscall feature required\n"
        "          targets: ${{ matrix.job.target }}\n"
        "          components: \"rustfmt\"\n"
    )
    new = (
        "      - name: Install Rust toolchain\n"
        "        # Backport upstream: rustup nuevo exige --force-non-host para toolchains non-host.\n"
        "        # Nightly obligatorio por la feature abi_thiscall.\n"
        "        shell: bash\n"
        "        run: |\n"
        "          rustup toolchain install nightly-2023-10-13-${{ matrix.job.target }} "
        "--target ${{ matrix.job.target }} --component rustfmt --profile minimal "
        "--no-self-update --force-non-host\n"
        "          rustup default nightly-2023-10-13-${{ matrix.job.target }} --force-non-host\n"
    )
    patch(FLUTTER_BUILD_YML, re.escape(old), new,
          "CI: toolchain sciter i686 con --force-non-host")


def patch_ci_runner_images(env: dict) -> None:
    """Backports upstream posteriores a 1.5.5: cambios en las imágenes de los runners.

    - Windows: la imagen ya no trae `unzip`; flutter-action deja un SDK vacío
      (rustdesk#17560) y el job sciter i686 falla tras compilar.
    - macOS Intel: Homebrew ya no publica binarios para Intel, así que
      `brew install llvm` compila LLVM y agota las 6 h del job (rustdesk#17569).
    """
    for old, new, desc in (
        (
            "          version: ${{ env.LLVM_VERSION }}\n\n"
            "      - name: Install flutter\n",
            "          version: ${{ env.LLVM_VERSION }}\n\n"
            "      - name: Ensure unzip is available for Flutter\n"
            "        shell: bash\n"
            "        run: |\n"
            "          if ! command -v unzip >/dev/null; then\n"
            "            choco install unzip --yes --no-progress\n"
            "            echo \"C:/ProgramData/chocolatey/bin\" >> \"$GITHUB_PATH\"\n"
            "          fi\n\n"
            "      - name: Install flutter\n",
            "CI: unzip para flutter-action en Windows",
        ),
        (
            "          unzip usbmmidd_v2.zip\n",
            "          pwsh -NoProfile -NonInteractive -Command "
            "'Expand-Archive usbmmidd_v2.zip -DestinationPath .'\n",
            "CI: Expand-Archive en el job sciter i686",
        ),
        (
            "          brew install llvm create-dmg\n",
            "          brew install create-dmg\n",
            "CI: macOS sin `brew install llvm`",
        ),
    ):
        if new in FLUTTER_BUILD_YML.read_text(encoding="utf-8"):
            applied.append(f"{desc}  (ya aplicado)")
            continue
        patch(FLUTTER_BUILD_YML, re.escape(old), new, desc)


def patch_macos_bundle(env: dict) -> None:
    """Renombra el bundle macOS a '<APP_NAME>.app' (por defecto RustDesk.app).

    Cambia PRODUCT_NAME (nombre del .app y del ejecutable interno) y ajusta las
    referencias 'RustDesk.app' del CI y del proyecto Xcode, con comillas porque
    el nombre lleva espacio.
    """
    app_name = env["APP_NAME"]

    def rename(path, pattern, repl, marker, desc, count=0, flags=0):
        """patch() idempotente: si ya está el marcador y no queda el patrón, salta."""
        text = path.read_text(encoding="utf-8")
        if marker in text and not re.search(pattern, text, flags):
            applied.append(f"{desc}  (ya aplicado)")
            return
        patch(path, pattern, repl, desc, count=count, flags=flags)

    # PRODUCT_NAME (regex sobre cualquier valor: idempotente de por sí)
    patch(
        MACOS_XCCONFIG,
        r'^PRODUCT_NAME = .*$',
        f'PRODUCT_NAME = {app_name}',
        "macOS: PRODUCT_NAME del bundle",
        flags=re.MULTILINE,
    )
    # create-dmg --icon "RustDesk.app" y --hide-extension "RustDesk.app"
    rename(
        FLUTTER_BUILD_YML, r'"RustDesk\.app"', f'"{app_name}.app"',
        f'"{app_name}.app"', "macOS CI: nombre del .app en create-dmg",
    )
    # Rutas del .app pasadas a create-dmg/codesign (con comillas por el espacio)
    rename(
        FLUTTER_BUILD_YML,
        r'\./flutter/build/macos/Build/Products/Release/RustDesk\.app',
        f'"./flutter/build/macos/Build/Products/Release/{app_name}.app"',
        f'Release/{app_name}.app"', "macOS CI: ruta del .app",
    )
    # Referencia del producto en el proyecto Xcode
    rename(
        MACOS_PBXPROJ, r'path = RustDesk\.app;', f'path = "{app_name}.app";',
        f'path = "{app_name}.app";', "macOS: product reference en project.pbxproj",
        count=1,
    )
    # BuildableName del scheme (flutter localiza el .app por aquí)
    rename(
        MACOS_XCSCHEME, r'BuildableName = "RustDesk\.app"',
        f'BuildableName = "{app_name}.app"',
        f'BuildableName = "{app_name}.app"', "macOS: BuildableName en el scheme",
    )
    # build.py copia el binario `service` dentro del .app; ruta hardcoded
    # RustDesk.app (con comillas para el shell por el espacio)
    rename(
        BUILD_PY,
        r'\./build/macos/Build/Products/Release/RustDesk\.app/Contents/MacOS/',
        f'"./build/macos/Build/Products/Release/{app_name}.app/Contents/MacOS/"',
        f'Release/{app_name}.app/Contents/MacOS/',
        "macOS: ruta del .app en build.py (copia del service)",
        count=1,
    )


def patch_disable_update_check(env: dict) -> None:
    """Desactiva la auto-comprobación de actualización del cliente.

    Un cliente con marca no debe avisar "hay versión nueva": las versiones las
    controla Fontis (releases propios). Además, con api-server el cliente compara
    contra la versión del rustdesk-api (p.ej. 2.7) y muestra un falso "versión
    inferior". `enable-check-update` es un ajuste LOCAL, así que va en
    OVERWRITE_LOCAL_SETTINGS (no en OVERWRITE_SETTINGS).
    """
    patch(
        CONFIG_RS,
        r'pub static ref OVERWRITE_LOCAL_SETTINGS: RwLock<HashMap<String, String>> =[^;]*;',
        'pub static ref OVERWRITE_LOCAL_SETTINGS: RwLock<HashMap<String, String>> = '
        'RwLock::new(HashMap::from([("enable-check-update".to_owned(), "N".to_owned())]));',
        "Cliente: sin auto-comprobación de actualización (enable-check-update=N)",
    )


def patch_default_input_source(env: dict) -> None:
    """macOS: 'Input source 2' por defecto para el equipo que controla.

    Input source 1 (grab de teclado de bajo nivel) es frágil con los cambios de
    foco/app y pierde el teclado al volver a apps Java/ERP como Abacus. Input
    source 2 lo evita. Va en DEFAULT_LOCAL_SETTINGS (no OVERWRITE) para que sea
    solo el valor por defecto y el usuario pueda cambiarlo. En clientes Windows
    esta opción no aplica (inofensiva).
    """
    patch(
        CONFIG_RS,
        r'pub static ref DEFAULT_LOCAL_SETTINGS: RwLock<HashMap<String, String>> =[^;]*;',
        'pub static ref DEFAULT_LOCAL_SETTINGS: RwLock<HashMap<String, String>> = '
        'RwLock::new(HashMap::from([("input-source".to_owned(), "Input source 2".to_owned())]));',
        "macOS: Input source 2 por defecto (teclado en Abacus tras cambiar de app)",
    )


FOCUS_FIX_MARKER = "pub mod focus_fix {"

RUST_FOCUS_FIX = r"""
// ============================================================================
// Fontis: focus_fix — foco de teclado en apps Java (AWT/Swing) al volver desde
// otra app con control remoto. Bug JDK-8185326 (reproducible también con Screen
// Sharing de Apple): un clic sintético sobre una ventana de una app que no está
// en primer plano la trae al frente, pero Java no recupera el foco hasta que la
// ventana vuelve a ser key window. Activar la app por API + AXRaise de la
// ventana clicada lo arregla (validado con osascript sobre Abacus ULC).
// Solo actúa cuando el clic cambia de app. Desactivable con la opción del
// servidor `enable-macos-focus-fix = "N"`.
// ============================================================================
pub mod focus_fix {
    use cocoa::base::{id, nil, BOOL, YES};
    use cocoa::foundation::NSString;
    use core_foundation::{
        array::{CFArrayGetCount, CFArrayGetValueAtIndex},
        base::{CFRelease, CFTypeRef, TCFType},
        string::{CFString, CFStringRef},
    };
    use core_graphics::{
        display::{kCGNullWindowID, kCGWindowListOptionOnScreenOnly, CGWindowListCopyWindowInfo},
        window::{kCGWindowBounds, kCGWindowLayer, kCGWindowOwnerPID},
    };
    use hbb_common::log;
    use objc::rc::autoreleasepool;
    use objc::{class, msg_send, sel, sel_impl};
    use std::os::raw::c_void;
    use std::sync::Mutex;
    use std::time::Duration;

    type AXUIElementRef = *const c_void;
    type AXError = i32;

    #[link(name = "ApplicationServices", kind = "framework")]
    extern "C" {
        fn AXUIElementCreateSystemWide() -> AXUIElementRef;
        fn AXUIElementSetMessagingTimeout(element: AXUIElementRef, timeout: f32) -> AXError;
        fn AXUIElementCopyElementAtPosition(
            application: AXUIElementRef,
            x: f32,
            y: f32,
            element: *mut AXUIElementRef,
        ) -> AXError;
        fn AXUIElementGetPid(element: AXUIElementRef, pid: *mut i32) -> AXError;
        fn AXUIElementCopyAttributeValue(
            element: AXUIElementRef,
            attribute: CFStringRef,
            value: *mut CFTypeRef,
        ) -> AXError;
        fn AXUIElementPerformAction(element: AXUIElementRef, action: CFStringRef) -> AXError;
    }

    const OPTION_KEY: &str = "enable-macos-focus-fix";
    const NS_APPLICATION_ACTIVATE_IGNORING_OTHER_APPS: u64 = 1 << 1;
    const DELAY_MS: u64 = 120;
    const AX_TIMEOUT_SECS: f32 = 0.5;

    struct Pending {
        pid: i32,
        x: i32,
        y: i32,
    }

    static PENDING: Mutex<Option<Pending>> = Mutex::new(None);

    fn enabled() -> bool {
        hbb_common::config::Config::get_bool_option(OPTION_KEY)
    }

    /// pid de la app en primer plano. Debe llamarse en el hilo principal.
    fn frontmost_pid() -> i32 {
        unsafe {
            let ws: id = msg_send![class!(NSWorkspace), sharedWorkspace];
            let app: id = msg_send![ws, frontmostApplication];
            if app == nil {
                return 0;
            }
            let pid: i32 = msg_send![app, processIdentifier];
            pid
        }
    }

    unsafe fn dict_f64(dict: id, key: &str) -> f64 {
        let k = NSString::alloc(nil).init_str(key);
        let v: id = msg_send![dict, valueForKey: k];
        let f: f64 = if v == nil {
            0.0
        } else {
            msg_send![v, doubleValue]
        };
        let _: () = msg_send![k, release];
        f
    }

    /// pid de la ventana normal (layer 0) más al frente que contiene el punto.
    fn window_owner_at(x: i32, y: i32) -> Option<i32> {
        unsafe {
            let list =
                CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID);
            if list.is_null() {
                return None;
            }
            let (fx, fy) = (x as f64, y as f64);
            let mut found = None;
            let n = CFArrayGetCount(list);
            for i in 0..n {
                let w: id = CFArrayGetValueAtIndex(list, i) as _;
                let layer: id = msg_send![w, valueForKey: kCGWindowLayer as id];
                if layer == nil {
                    continue;
                }
                let layer: i32 = msg_send![layer, intValue];
                if layer != 0 {
                    continue;
                }
                let bounds: id = msg_send![w, valueForKey: kCGWindowBounds as id];
                if bounds == nil {
                    continue;
                }
                let (bx, by) = (dict_f64(bounds, "X"), dict_f64(bounds, "Y"));
                let (bw, bh) = (dict_f64(bounds, "Width"), dict_f64(bounds, "Height"));
                if fx < bx || fy < by || fx >= bx + bw || fy >= by + bh {
                    continue;
                }
                let pid: id = msg_send![w, valueForKey: kCGWindowOwnerPID as id];
                if pid == nil {
                    continue;
                }
                let pid: i32 = msg_send![pid, intValue];
                found = Some(pid);
                break;
            }
            CFRelease(list as _);
            found
        }
    }

    /// Llamar justo ANTES de inyectar el mouse-down izquierdo (hilo principal).
    pub fn before_left_down() {
        let mut pending = PENDING.lock().unwrap();
        *pending = None;
        if !enabled() {
            return;
        }
        let (x, y) = match super::get_cursor_pos() {
            Some(p) => p,
            None => return,
        };
        let pid = match window_owner_at(x, y) {
            Some(pid) => pid,
            None => return,
        };
        if pid <= 0 || pid == std::process::id() as i32 || pid == frontmost_pid() {
            return;
        }
        *pending = Some(Pending { pid, x, y });
    }

    /// Llamar justo DESPUÉS de inyectar el mouse-up izquierdo (hilo principal).
    pub fn after_left_up() {
        let p = match PENDING.lock().unwrap().take() {
            Some(p) => p,
            None => return,
        };
        dispatch::Queue::main().exec_after(Duration::from_millis(DELAY_MS), move || {
            activate_and_raise(p.pid, p.x, p.y);
        });
    }

    fn activate_and_raise(pid: i32, x: i32, y: i32) {
        autoreleasepool(|| unsafe {
            let sys = AXUIElementCreateSystemWide();
            if sys.is_null() {
                return;
            }
            AXUIElementSetMessagingTimeout(sys, AX_TIMEOUT_SECS);
            let mut elem: AXUIElementRef = std::ptr::null();
            let err = AXUIElementCopyElementAtPosition(sys, x as f32, y as f32, &mut elem);
            CFRelease(sys as _);
            if err != 0 || elem.is_null() {
                log::debug!("focus_fix: sin elemento bajo el cursor (err {})", err);
                return;
            }
            // Si la ventana clicada ya no está bajo el cursor (cerrada/minimizada), no tocar nada.
            let mut elem_pid: i32 = 0;
            if AXUIElementGetPid(elem, &mut elem_pid) != 0 || elem_pid != pid {
                CFRelease(elem as _);
                return;
            }
            let app: id = msg_send![
                class!(NSRunningApplication),
                runningApplicationWithProcessIdentifier: pid
            ];
            let mut activated = false;
            if app != nil {
                let ok: BOOL =
                    msg_send![app, activateWithOptions: NS_APPLICATION_ACTIVATE_IGNORING_OTHER_APPS];
                activated = ok == YES;
            }
            let mut raised = false;
            let mut win: CFTypeRef = std::ptr::null();
            let attr = CFString::new("AXWindow");
            if AXUIElementCopyAttributeValue(elem, attr.as_concrete_TypeRef(), &mut win) == 0
                && !win.is_null()
            {
                let action = CFString::new("AXRaise");
                raised = AXUIElementPerformAction(win as AXUIElementRef, action.as_concrete_TypeRef())
                    == 0;
                CFRelease(win);
            }
            CFRelease(elem as _);
            log::info!("focus_fix: pid {} activated={} raised={}", pid, activated, raised);
        });
    }
}
"""


def patch_macos_java_focus(env: dict) -> None:
    """macOS (lado controlado): foco de teclado en apps Java al volver desde otra app.

    Bug JDK-8185326: con control remoto (también Screen Sharing de Apple) un clic
    sintético sobre una ventana Java de una app que no está en primer plano la
    trae al frente pero Swing no recupera el foco de teclado (caso Abacus ULC,
    2026-10-11). Validado con osascript: activar la app y hacer AXRaise de la
    ventana lo arregla. Se añade el módulo `focus_fix` a macos.rs y dos hooks en
    input_service.rs (antes del mouse-down y tras el mouse-up izquierdos). Solo
    actúa si el clic cambia de app. Opción del servidor `enable-macos-focus-fix=N`
    lo desactiva.
    """
    text = MACOS_RS.read_text(encoding="utf-8")
    if FOCUS_FIX_MARKER in text:
        applied.append("macOS focus_fix: módulo en macos.rs  (ya aplicado)")
    else:
        MACOS_RS.write_text(text.rstrip("\n") + "\n" + RUST_FOCUS_FIX.rstrip("\n") + "\n",
                            encoding="utf-8")
        applied.append(
            f"macOS focus_fix: módulo en macos.rs  ->  {rel(MACOS_RS)}")
    text = INPUT_SERVICE_RS.read_text(encoding="utf-8")
    if "focus_fix::before_left_down" in text:
        applied.append("macOS focus_fix: hooks en input_service.rs  (ya aplicado)")
        return
    patch(
        INPUT_SERVICE_RS,
        re.escape("                allow_err!(en.mouse_down(MouseButton::Left));"),
        '                #[cfg(target_os = "macos")]\n'
        '                crate::platform::macos::focus_fix::before_left_down();\n'
        '                allow_err!(en.mouse_down(MouseButton::Left));',
        "macOS focus_fix: hook antes del mouse-down izquierdo",
    )
    patch(
        INPUT_SERVICE_RS,
        re.escape("                en.mouse_up(MouseButton::Left);"),
        '                en.mouse_up(MouseButton::Left);\n'
        '                #[cfg(target_os = "macos")]\n'
        '                crate::platform::macos::focus_fix::after_left_up();',
        "macOS focus_fix: hook tras el mouse-up izquierdo",
    )


def patch_server_lock(env: dict) -> None:
    """OVERWRITE_SETTINGS: servidor bloqueado (opcional) y auto-update siempre apagado.

    `allow-auto-update=N` se fuerza siempre: con la casilla "Auto update" marcada
    (Windows instalado la muestra aunque sea cliente propio), el actualizador de
    upstream descargaría RustDesk de stock, sin marca ni servidor.
    """
    lock = env.get("LOCK_SERVER_SETTINGS", "false").lower() == "true"
    pattern = r'pub static ref OVERWRITE_SETTINGS: RwLock<HashMap<String, String>> =[^;]*;'
    entries = []
    if lock:
        entries += [
            ("custom-rendezvous-server", env["RENDEZVOUS_SERVER"]),
            ("key", env["RS_PUB_KEY"]),
        ]
        if env.get("API_SERVER"):
            entries.append(("api-server", env["API_SERVER"]))
        desc = "Servidor bloqueado y auto-update apagado (OVERWRITE_SETTINGS)"
    else:
        desc = "Servidor editable, auto-update apagado (OVERWRITE_SETTINGS)"
    entries.append(("allow-auto-update", "N"))
    rust_entries = ", ".join(
        f'("{rust_str(k)}".to_owned(), "{rust_str(v)}".to_owned())' for k, v in entries
    )
    replacement = (
        "pub static ref OVERWRITE_SETTINGS: RwLock<HashMap<String, String>> = "
        f"RwLock::new(HashMap::from([{rust_entries}]));"
    )
    patch(CONFIG_RS, pattern, replacement, desc)


MACOS_PRIV_DIR = SRC / "src" / "platform" / "privileges_scripts"

# correct_app_name() (macos.rs) cambia "RustDesk" por el nombre de la app antes de
# ejecutar estos scripts; con un espacio ("Fontis Remote") las rutas y etiquetas
# sin comillas se partían y el servicio root nunca se instalaba ni se quitaba.
MACOS_INSTALL_QUOTING = [
    ('  set prefs2_toml to quoted form of (prefs_dir & "RustDesk2.toml")\n',
     '  set prefs2_toml to quoted form of (prefs_dir & "RustDesk2.toml")\n'
     '  set daemon_plist_q to quoted form of "/Library/LaunchDaemons/com.carriez.RustDesk_service.plist"\n'
     '  set agent_plist_q to quoted form of "/Library/LaunchAgents/com.carriez.RustDesk_server.plist"\n'
     '  set root_prefs_q to quoted form of "/var/root/Library/Preferences/com.carriez.RustDesk/"\n'
     '  set daemon_target_q to quoted form of "system/com.carriez.RustDesk_service"\n'),
    ('" > /Library/LaunchDaemons/com.carriez.RustDesk_service.plist && chown root:wheel '
     '/Library/LaunchDaemons/com.carriez.RustDesk_service.plist;"',
     '" > " & daemon_plist_q & " && chown root:wheel " & daemon_plist_q & ";"'),
    ('" > /Library/LaunchAgents/com.carriez.RustDesk_server.plist && chown root:wheel '
     '/Library/LaunchAgents/com.carriez.RustDesk_server.plist;"',
     '" > " & agent_plist_q & " && chown root:wheel " & agent_plist_q & ";"'),
    ('"cp -rf " & prefs_toml & " /var/root/Library/Preferences/com.carriez.RustDesk/;"',
     '"cp -rf " & prefs_toml & " " & root_prefs_q & ";"'),
    ('"cp -rf " & prefs2_toml & " /var/root/Library/Preferences/com.carriez.RustDesk/;"',
     '"cp -rf " & prefs2_toml & " " & root_prefs_q & ";"'),
    ('"launchctl bootout system/com.carriez.RustDesk_service 2>/dev/null || launchctl unload -w '
     '/Library/LaunchDaemons/com.carriez.RustDesk_service.plist 2>/dev/null || true; launchctl '
     'bootstrap system /Library/LaunchDaemons/com.carriez.RustDesk_service.plist 2>/dev/null || '
     'launchctl load -w /Library/LaunchDaemons/com.carriez.RustDesk_service.plist;"',
     '"launchctl bootout " & daemon_target_q & " 2>/dev/null || launchctl unload -w " & '
     'daemon_plist_q & " 2>/dev/null || true; launchctl bootstrap system " & daemon_plist_q & '
     '" 2>/dev/null || launchctl load -w " & daemon_plist_q & ";"'),
]
MACOS_UNINSTALL_QUOTING = [
    ('set sh1 to "launchctl unload -w /Library/LaunchDaemons/com.carriez.RustDesk_service.plist;"\n',
     'set daemon_plist_q to quoted form of "/Library/LaunchDaemons/com.carriez.RustDesk_service.plist"\n'
     'set agent_plist_q to quoted form of "/Library/LaunchAgents/com.carriez.RustDesk_server.plist"\n'
     'set sh1 to "launchctl unload -w " & daemon_plist_q & ";"\n'),
    ('set sh2 to "/bin/rm /Library/LaunchDaemons/com.carriez.RustDesk_service.plist;"',
     'set sh2 to "/bin/rm " & daemon_plist_q & ";"'),
    ('set sh3 to "/bin/rm /Library/LaunchAgents/com.carriez.RustDesk_server.plist;"',
     'set sh3 to "/bin/rm " & agent_plist_q & ";"'),
]


def patch_macos_service_quoting(env: dict) -> None:
    """Comillas en las rutas del servicio macOS (install/uninstall.scpt)."""
    for name, edits in (("install.scpt", MACOS_INSTALL_QUOTING),
                        ("uninstall.scpt", MACOS_UNINSTALL_QUOTING)):
        path = MACOS_PRIV_DIR / name
        for i, (old, new) in enumerate(edits, 1):
            if new in path.read_text(encoding="utf-8"):
                applied.append(f"macOS {name}: comillas {i}/{len(edits)}  (ya aplicado)")
                continue
            patch(path, re.escape(old), new.replace("\\", "\\\\"),
                  f"macOS {name}: comillas {i}/{len(edits)}")


# ----------------------------------------------------------------------------
# Iconos y logo
# ----------------------------------------------------------------------------

def find_asset(name: str):
    for base in (ICONS_DIR, PROJECT_ROOT):
        candidate = base / name
        if candidate.exists():
            return candidate
    return None


def patch_icons(env: dict) -> None:
    try:
        from PIL import Image
    except ImportError:
        warnings.append(
            "Pillow no está instalado (python -m pip install pillow): iconos NO generados."
        )
        return

    logo_name = env.get("LOGO_FILE", "logo_fontis_primary.png")
    logo_path = find_asset(logo_name)
    icon_path = find_asset("icon-1024.png")

    if icon_path is None and logo_path is None:
        warnings.append("Sin logo ni icono en branding/icons/: se conservan los de RustDesk.")
        return

    if icon_path is not None:
        master = Image.open(icon_path).convert("RGBA")
    else:
        # Placeholder: logo centrado en lienzo cuadrado transparente.
        logo = Image.open(logo_path).convert("RGBA")
        side = 1024
        master = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        scale = min(side * 0.86 / logo.width, side * 0.86 / logo.height)
        resized = logo.resize(
            (max(1, round(logo.width * scale)), max(1, round(logo.height * scale))),
            Image.LANCZOS,
        )
        master.paste(resized, ((side - resized.width) // 2, (side - resized.height) // 2), resized)
        warnings.append(
            "Icono cuadrado generado como PLACEHOLDER a partir del logo horizontal. "
            "Para producción, añade branding/icons/icon-1024.png (1024x1024)."
        )

    def save_png(target: Path, size: int) -> None:
        master.resize((size, size), Image.LANCZOS).save(target, format="PNG")
        applied.append(f"Icono {size}x{size}  ->  {rel(target)}")

    def save_ico(target: Path) -> None:
        base = master.resize((256, 256), Image.LANCZOS)
        base.save(target, format="ICO",
                  sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
        applied.append(f"Icono ICO  ->  {rel(target)}")

    res = SRC / "res"
    save_png(res / "icon.png", 1024)
    save_png(res / "mac-icon.png", 1024)
    save_png(res / "32x32.png", 32)
    save_png(res / "64x64.png", 64)
    save_png(res / "128x128.png", 128)
    save_png(res / "128x128@2x.png", 256)
    save_png(SRC / "flutter" / "assets" / "icon.png", 256)

    save_ico(res / "icon.ico")
    save_ico(res / "tray-icon.ico")
    save_ico(SRC / "flutter" / "windows" / "runner" / "resources" / "app_icon.ico")

    # ICNS para macOS con varias resoluciones
    icns_target = SRC / "flutter" / "macos" / "Runner" / "AppIcon.icns"
    icns_sizes = [512, 256, 128, 64, 32, 16]
    master.resize((1024, 1024), Image.LANCZOS).save(
        icns_target, format="ICNS",
        append_images=[master.resize((s, s), Image.LANCZOS) for s in icns_sizes],
    )
    applied.append(f"Icono ICNS  ->  {rel(icns_target)}")

    # Iconos de bandeja de macOS (mantener dimensiones originales)
    for tray_name in ("mac-tray-dark-x2.png", "mac-tray-light-x2.png"):
        tray_target = res / tray_name
        if tray_target.exists():
            w, h = Image.open(tray_target).size
            master.resize((w, h), Image.LANCZOS).save(tray_target, format="PNG")
            applied.append(f"Icono bandeja macOS  ->  {rel(tray_target)}")

    # Logo de cabecera dentro de la app (máx 300x60, BoxFit.contain)
    if logo_path is not None:
        assets = SRC / "flutter" / "assets"
        logo = Image.open(logo_path).convert("RGBA")
        logo.save(assets / "logo.png", format="PNG")
        applied.append(f"Logo de cabecera  ->  {rel(assets / 'logo.png')}")
        for variant, target in (("logo_light.png", "logo_light.png"),
                                ("logo_dark.png", "logo_dark.png")):
            source = find_asset(variant)
            if source is not None:
                Image.open(source).convert("RGBA").save(assets / target, format="PNG")
                applied.append(f"Logo ({variant})  ->  {rel(assets / target)}")


# ----------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-placeholders", action="store_true",
                        help="Permite valores CAMBIAR_* (solo para probar el script)")
    parser.add_argument("--skip-icons", action="store_true",
                        help="No toca iconos ni logo")
    args = parser.parse_args()

    if not SRC.exists():
        fail(f"No existe {SRC}. Clona primero el código fuente de RustDesk.")
    if not CONFIG_RS.exists():
        fail(f"No existe {CONFIG_RS}. Inicializa el submódulo: "
             "git -C rustdesk submodule update --init")

    env = load_env(ENV_FILE)
    for required in ("APP_NAME", "RENDEZVOUS_SERVER", "RS_PUB_KEY"):
        if not env.get(required):
            fail(f"Falta {required} en {ENV_FILE}")
    placeholders = [k for k, v in env.items() if "CAMBIAR" in v]
    if placeholders and not args.allow_placeholders:
        fail(
            f"Estos valores de {ENV_FILE.name} siguen sin rellenar: {', '.join(placeholders)}.\n"
            "  Rellénalos con los datos reales del servidor (o usa --allow-placeholders "
            "solo para probar)."
        )

    patch_server(env)
    patch_app_name(env)
    patch_disable_update_check(env)
    patch_default_input_source(env)
    patch_remove_armv7_sciter(env)
    patch_gitignore(env)
    patch_readme_header(env)
    patch_readme_urls(env)
    patch_readme_cleanup(env)
    patch_windows_packaging(env)
    patch_windows_install_rename(env)
    patch_windows_app_name_space(env)
    patch_joined_notice(env)
    patch_linux_app_id(env)
    patch_service_recovery(env)
    patch_ci_triggers(env)
    patch_ci_resilience(env)
    patch_ci_sciter_toolchain(env)
    patch_ci_runner_images(env)
    patch_macos_bundle(env)
    patch_macos_java_focus(env)
    patch_macos_service_quoting(env)
    patch_server_lock(env)
    if not args.skip_icons:
        patch_icons(env)

    print("\n=== Branding aplicado ===")
    for line in applied:
        print(f"  [ok] {line}")
    if placeholders:
        warnings.append(
            f"El árbol contiene PLACEHOLDERS ({', '.join(placeholders)}): NO compilar así."
        )
    if warnings:
        print("\n=== Avisos ===")
        for line in warnings:
            print(f"  [!] {line}")
    print(f"\nRevisa los cambios con:  git -C rustdesk diff  (y dentro de libs/hbb_common)")


if __name__ == "__main__":
    main()
