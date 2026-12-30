# Fontis Remote

Fork de [RustDesk](https://github.com/rustdesk/rustdesk) **1.5.5** con la marca
Fontis y el servidor propio embebido. Este repositorio es autocontenido: incluye
la configuración de branding y el script que la aplica.

- Servidor embebido: `rustdesk.fontisberatung.ch` (bloqueado en ajustes del cliente)
- Configuración: [branding/branding.env](branding/branding.env)
- Script: `python scripts/apply_branding.py` (idempotente; re-ejecutar tras cambiar
  branding.env o los iconos, luego commitear)

## Generar instaladores

Push de un tag con formato `X.Y.Z-N` (por ejemplo `1.4.9-1`):

```
git tag 1.4.9-2
git push origin 1.4.9-2
```

El workflow **Flutter Tag Build** compila Windows (.exe/.msi), macOS (.dmg x64 y
arm64) y Linux (.deb/.rpm/AppImage/Flatpak) y publica todo en el Release del tag.
Alternativa manual: Actions → *Flutter Nightly Build* → Run workflow.

Los workflows de build declaran `permissions: contents: write` explícitamente,
así que funcionan aunque el default de la organización sea solo-lectura (no hace
falta tocar Settings → Actions).

Los jobs de Android/iOS/web pueden fallar sin claves de firma; no afectan a los
instaladores de escritorio. Los binarios van sin firma de código: Windows
SmartScreen y macOS Gatekeeper mostrarán aviso de editor desconocido.

## Cambios respecto a upstream

1. `libs/hbb_common/src/config.rs`: servidor, clave pública, nombre de app y
   `OVERWRITE_SETTINGS` (bloqueo de servidor). El submódulo `hbb_common` está
   **vendorizado** (carpeta normal) para mantener un solo repositorio.
2. Metadatos/nombre visible: `Runner.rc` (Windows), `Info.plist` (macOS),
   `res/*.desktop` (Linux).
3. Iconos y logo de cabecera (`flutter/assets/logo.png`, `res/*`, ICO/ICNS).
4. CI: cron nocturno y publicación F-Droid desactivados (solo builds manuales o
   por tag). Backports de upstream: `setuptools_scm<10` para AppImage y, desde
   1.5.5, `unzip` en Windows y macOS sin `brew install llvm` (cambios en las
   imágenes de los runners).
5. Empaquetado Windows: metadatos del exe portable (`libs/portable/Cargo.toml`)
   y MSI con nombre/fabricante propios (el job renombra el exe del dist a
   "Fontis Remote.exe" y llama a `preprocess.py --app-name`; `preprocess.py`
   parcheado para rutas con espacios). El MSI instala en "Fontis Remote" y así
   aparece en Agregar/Quitar programas.
6. macOS, lado controlado: módulo `focus_fix` en `src/platform/macos.rs` con
   hooks en `src/server/input_service.rs`. Tras un clic que cambia de app,
   activa la app y hace AXRaise de la ventana clicada: las apps Java (Abacus
   ULC) no recuperaban el foco de teclado con entrada remota (JDK-8185326).
   Se desactiva con la opción del servidor `enable-macos-focus-fix = "N"`.
7. Windows: comillas en los comandos de `src/platform/windows.rs` y espacio
   admitido en `validate_install_app_name`, para que el instalador `.exe`
   funcione con "Fontis Remote".
8. Aviso a quien ya está conectado cuando otra persona entra en el mismo equipo
   (`announce_to_other_users` en `src/server/connection.rs`; textos en
   `src/lang/es.rs` y `de.rs`).

## Actualizar a una nueva versión de RustDesk

Clonar la nueva etiqueta upstream limpia, restaurar `branding/`, `scripts/` y
`FONTIS.md`, re-ejecutar el script (falla en voz alta si upstream cambió los
patrones esperados), re-aplicar los ajustes de CI del punto 4 y commitear.
El documento maestro con más detalle vive en el proyecto local
`f:\Proyectos\Fontis\Rustdesk\README.md`.
