# MyShell Client (Windows / Ubuntu)

Cliente Python de MyShell para VentasHLG. La comunicación con el panel web se realiza directamente mediante Google Drive API. Cada instalación conserva un UUID v4 propio en `client/conf.ini` y utiliza su carpeta individual en Google Drive.

## Requisitos

- Python 3.9 o superior.
- Google Drive API habilitada en el proyecto Google Cloud utilizado por MyShell.
- Archivo OAuth de tipo **Desktop app**, descargado como `credentials.json`.
- Cuenta Google autorizada como usuario de prueba si la aplicación OAuth está en modo Testing.

## Instalación en Windows (CMD)

Desde la carpeta del repositorio:

```bat
cd /d D:\Radel\github\tmp\client
python -m venv venv
venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Asegúrate de que el comando `python` corresponde a tu instalación de Python de 64 bits. Copia el JSON OAuth del cliente **MyShell-Python** en:

```
client\credentials.json
```

Inicia el cliente:

```bat
python main.py
```

La primera vez se abrirá el navegador para autorizar Google Drive. Al terminar, el cliente guardará el token local en `client/token.json`. No compartas ninguno de esos dos JSON.

## Instalación en Ubuntu

Desde la carpeta del repositorio:

```bash
cd client
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Copia el JSON OAuth Desktop a `client/credentials.json` y ejecuta:

```bash
python main.py
```

## Configuración local

En el primer inicio se crea `client/conf.ini` automáticamente. El UUID se genera una sola vez y se conserva en ejecuciones posteriores.

Valores configurables:

- `IDENTIFICADOR`: UUID v4 persistente del cliente. No lo cambies si deseas conservar su identidad en Drive.
- `PATH`: programa hijo que recibirá las tareas; por defecto `worker.py`.
- `GOOGLE_CREDENTIALS`: JSON OAuth Desktop; por defecto `credentials.json`.
- `GOOGLE_TOKEN`: token OAuth local; por defecto `token.json`.
- `POLL_SECONDS`: frecuencia de consulta de `cmd.txt`; por defecto 5 segundos.
- `OUTPUT_SYNC_SECONDS`: frecuencia de actualización de `output.txt`; por defecto 3 segundos.

No subas `conf.ini`, `credentials.json`, `token.json` ni el entorno virtual. Están excluidos en `client/.gitignore`.

## Estructura creada en Google Drive

```
MyShell/
├── clientes/
│   └── <UUID-v4>/
│       ├── cmd.txt
│       ├── output.txt
│       ├── name.txt
│       └── status.txt
└── servidor/
    └── clients.json
```

El cliente crea las carpetas y archivos que falten. Actualiza también el índice central `servidor/clients.json` con el UUID, el ID de carpeta y la última comunicación.

## Protocolo de comandos y salida

- El hilo de consulta lee `cmd.txt`. Si encuentra texto, lo lee y vacía el archivo; después entrega el texto al proceso hijo mediante stdin.
- El proceso hijo actual es `worker.py`, que acepta únicamente las tareas de diagnóstico predefinidas: `status`, `hostname`, `uptime` y `disk_usage`. No ejecuta comandos arbitrarios del sistema.
- Dos hilos leen stdout y stderr del proceso hijo. Ambos agregan texto al mismo acumulador, sin etiquetas ni distinción de origen.
- El proceso principal actualiza `output.txt` periódicamente con todo el texto acumulado desde el inicio del proceso. Cada actualización reemplaza el archivo remoto con el acumulado completo.
- `status.txt` informa el estado y la última comunicación.

El panel PHP de VentasHLG consulta `cmd.txt` y `output.txt` desde Google Drive. No se modifica el repositorio VentasHLG desde este proyecto.

## Pruebas

Desde `client/` con el entorno virtual activo:

```bat
python -m unittest discover -v
```

## Seguridad

- Mantén OAuth en HTTPS y protege los archivos de credenciales.
- Si la aplicación OAuth está en modo Testing, Google puede limitar la duración de los refresh tokens.
- El proceso hijo no utiliza `shell=True` y solo acepta las tareas predefinidas implementadas en `worker.py`.
