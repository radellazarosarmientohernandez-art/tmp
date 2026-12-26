# MyShell Client (Ubuntu)

Cliente Python para MyShell de VentasHLG. La comunicación se realiza mediante FTP tradicional y archivos de texto plano; no utiliza la API HTTP ni JSON.

## Configuración

Desde `client`, ejecuta `python3 main.py`. Si no existe `conf.ini`, se genera automáticamente. Completa:

- `FTP_HOST`
- `FTP_USER`
- `FTP_PASSWORD`
- `FTP_PORT` (normalmente 21)
- `FTP_REMOTE_DIR` (por defecto `myshell/clientes`, relativo a la carpeta inicial de la cuenta FTP)

No se subas `conf.ini` a GitHub. El archivo está excluido por `.gitignore`.

**Importante:** FTP tradicional transmite usuario, contraseña y datos sin cifrar. Úsalo únicamente si aceptas ese riesgo y protege `conf.ini` con permisos de archivo adecuados.

## Archivos por cliente

En `FTP_REMOTE_DIR/IDENTIFICADOR` se crean:

- `cmd.txt`: tarea pendiente, consumida mediante renombrado antes de procesarla.
- `output.txt`: salida acumulada mediante FTP APPE.
- `name.txt`: nombre asignado desde el panel web.
- `.htaccess`: bloquea el acceso HTTP directo a los archivos.

El panel PHP de VentasHLG lee y escribe los mismos archivos en `website/myshell/clientes`.

## Tareas permitidas

- `status`
- `hostname`
- `uptime`
- `disk_usage`

No se ejecutan comandos arbitrarios del sistema. Pulsa Ctrl+C para detener el cliente.
