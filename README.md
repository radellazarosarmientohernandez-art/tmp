# MyShell Client (Ubuntu)

Cliente Python para el módulo independiente MyShell de VentasHLG.

## Archivos

- `client/main.py`: registra el identificador, mantiene el ciclo de consulta y supervisa el proceso hijo.
- `client/worker.py`: trabajador local con operaciones de diagnóstico permitidas.
- `client/conf.ini.example`: ejemplo de configuración.

## Primera ejecución

Desde la carpeta del repositorio:

```bash
cd client
python3 main.py
```

La primera ejecución crea `conf.ini` y genera un UUID si aún no existe. Edita ese archivo y configura `API_KEY` con la misma clave privada del servidor. Verifica también `SERVER_URL`.

Después:

```bash
python3 main.py
```

El identificador se conserva en `conf.ini`. El cliente se registra enviando únicamente ese ID en el cuerpo de la petición. El nombre descriptivo solo se asigna desde el panel administrador.

## Tareas soportadas

El administrador puede solicitar únicamente:

- `status`
- `hostname`
- `uptime`
- `disk_usage`

El trabajador rechaza cualquier otra entrada. No se utiliza shell del sistema ni se ejecutan comandos arbitrarios recibidos por Internet. Las peticiones HTTP son independientes, usan HTTPS y requieren una clave compartida.

## Detener

Pulsa Ctrl+C en la terminal.
