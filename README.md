# MyShell Client (Ubuntu / Windows)

Cliente Python para MyShell de VentasHLG. La comunicación con el servidor se realiza mediante la API HTTPS, usando POST con campos URL-encoded y respuestas de texto plano. Ya no necesita FTP ni bibliotecas externas.

## Configuración

Desde la carpeta \`client\`, ejecuta:

\`\`\`bash
python3 main.py
\`\`\`

En Windows:

\`\`\`cmd
py main.py
\`\`\`

En el primer inicio se crea automáticamente \`conf.ini\`. Completa:

- \`API_URL\`: dirección de \`api.php\` en VentasHLG.
- \`API_KEY\`: clave privada configurada en el servidor.
- \`POLL_SECONDS\`: intervalo de consulta, mínimo 5 segundos.
- \`REQUEST_TIMEOUT\`: tiempo máximo de espera de cada petición.

No publiques ni compartas \`conf.ini\`. Está excluido de Git mediante \`.gitignore\`.

## Protocolo

El cliente envía solicitudes POST con:

- \`Content-Type: text/plain; charset=utf-8\`
- \`X-API-Key: [clave privada]\`
- Cuerpo URL-encoded: \`action=...\&id=...\`

Acciones utilizadas:

- \`register\`: registra el identificador del equipo.
- \`pull\`: consulta y consume una tarea pendiente.
- \`report\`: envía una línea de salida al servidor.

El servidor responde con texto plano, por ejemplo:

\`\`\`text
OK
action=pull
task=hostname
\`\`\`

## Tareas permitidas

- \`status\`
- \`hostname\`
- \`uptime\`
- \`disk_usage\`

No se ejecutan comandos arbitrarios del sistema. El cliente mantiene el identificador del equipo entre ejecuciones. Pulsa Ctrl+C para detenerlo.

## Seguridad

La API debe utilizar HTTPS y la clave debe mantenerse privada. Si una clave se ha compartido accidentalmente, debe sustituirse en la configuración del servidor y actualizarse en el archivo local \`conf.ini\`.
