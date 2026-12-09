# Presentar ¡Habla! desde otra red con Cloudflare Tunnel

**Para qué.** El modo `real` necesita las dos GPU del PC de Nicolás (Gemma 4 31B, Cohere y Libra), así que el PC no se puede llevar a un auditorio. Con un túnel, el PC sigue siendo el backend y en la sala basta un navegador con la URL pública.

**Toca:** S05 (canal de voz en la demo). Cambia la entrada de la plataforma (`habla/config.py`, `habla/app.py`, `habla/ws.py` y `vite.config.js`), que es del módulo de Sebastián; se propone en un PR para su revisión.

## Cómo funciona

```text
Navegador (sala) ──HTTPS/WSS──▶ Cloudflare ◀── túnel saliente ── cloudflared (PC)
                                                                   │
                                                          Vite :3000 ── proxy /api/v1 + WS ──▶ FastAPI :8000 ──▶ llama-server / voz
```

- `cloudflared` abre una conexión **saliente** hacia Cloudflare. No hay que abrir puertos en el router ni tener IP pública.
- La URL es HTTPS. Es necesario: fuera de `localhost`, el navegador solo permite el micrófono (`getUserMedia`) en HTTPS.
- El túnel apunta a Vite (:3000), que ya reenvía la API y el WebSocket a :8000. Todo sale por una sola URL.

## Cambio en la entrada: `HABLA_PUBLIC_ORIGIN`

La API solo aceptaba el host `localhost`/`127.0.0.1` y los orígenes de `LOCAL_ORIGINS`; Vite 8 bloquea también los hosts desconocidos. Por el túnel llegan `Host: <id>.trycloudflare.com` y `Origin: https://<id>.trycloudflare.com`.

| Variable | Valor | Efecto |
| --- | --- | --- |
| `HABLA_PUBLIC_ORIGIN` | `https://<host>`, sin puerto, ruta ni barra final | La API acepta ese host y **solo** ese origen, en HTTP y en el WebSocket. Vite lo añade a `allowedHosts` en `dev` y `preview`. |
| (sin definir) | — | Comportamiento idéntico al anterior: solo loopback. |

No se admite un comodín (`*.trycloudflare.com`), así que otra página de internet sigue sin poder usar la API desde el navegador de quien presenta. Un valor mal formado detiene el arranque con un error que nombra la variable.

## Procedimiento el día de la presentación

Desde la raíz del repositorio, cada paso en su propia terminal. Si ya tienes `npm run dev` o la API abiertas, ciérralas antes: usan los mismos puertos.

1. **Instalar `cloudflared`** (una sola vez):

   ```sh
   curl -LO https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb
   sudo dpkg -i cloudflared-linux-amd64.deb
   ```

2. **Abrir el túnel** (*quick tunnel*: sin cuenta ni dominio) y copiar la URL `https://….trycloudflare.com` que imprime:

   ```sh
   cloudflared tunnel --url http://127.0.0.1:3000
   ```

   La URL cambia cada vez que se reinicia `cloudflared`. Si se reinicia, hay que repetir los pasos 4 y 5 con la URL nueva.

3. **Modelos:** `servicios/servidores.sh`.

4. **API en modo real:**

   ```sh
   HABLA_PUBLIC_ORIGIN=https://….trycloudflare.com HABLA_MODE=real uv run --locked python -m uvicorn habla.app:app --host 127.0.0.1 --port 8000 --ws-max-size 8192
   ```

5. **Web compilada:** `vite preview` sirve `web/dist` en :3000 con el mismo proxy. Carga unos 2,8 MB en pocas peticiones, mientras que `npm run dev` pide muchos módulos sueltos por el túnel.

   ```sh
   npm run build
   HABLA_PUBLIC_ORIGIN=https://….trycloudflare.com npx vite preview
   ```

6. **En la sala:** abrir `https://….trycloudflare.com/practica` y permitir el micrófono.

   Para que la demostración no se alargue, elige **1 min** en «Duración de conversación». Es una opción añadida el 2026-12-08 a pedido de Nicolás, además de 5 y 10 min (`Duration = Literal[60, 300, 600]`, esquema `contracts/v1.json` regenerado). Se aparta de RF-13, que pide 5 o 10 min: es solo para demostraciones. Con 1 minuto caben unos pocos turnos, pero el cierre, la corrección y el informe son iguales.

Al terminar, cierra `cloudflared` (Ctrl+C). La app no tiene autenticación: mientras el túnel esté abierto, cualquiera con la URL puede usarla.

Si alguien del equipo tiene un dominio en Cloudflare, un *named tunnel* (`cloudflared tunnel login`, `cloudflared tunnel create`) da una URL fija y se puede proteger con Cloudflare Access. Para una presentación, el *quick tunnel* basta.

## Cuánto internet hace falta

Calculado con el perfil de audio del canal ([channel.py](../../habla/channel.py)). El audio va sin comprimir.

| Flujo | Formato | Caudal |
| --- | --- | --- |
| Voz del estudiante (sala → PC) | PCM s16 mono 16 kHz: 640 B + 56 B de cabecera cada 20 ms | ≈ 0,28 Mbit/s, solo mientras habla |
| Voz del tutor (PC → sala) | PCM s16 mono 24 kHz: 960 B + 56 B cada 20 ms, al ritmo de reproducción ([orchestration.py](../../habla/orchestration.py), `play`) | ≈ 0,41 Mbit/s mientras habla el tutor |
| Página | build de Vite | 2,8 MB una sola vez |
| Eventos (transcripción, IPA, estado) | JSON | despreciable |

- **Mínimo:** ~1 Mbit/s de subida y de bajada, en la sala y en casa.
- **Recomendado:** 5 Mbit/s o más en ambos sentidos, para tener margen ante otros usos de la red. En casa, el PC por cable: su subida es la que lleva la voz del tutor.
- **Datos:** una práctica de 10 minutos gasta unos 20–30 MB (como máximo, unos 50 MB si los dos hablaran todo el tiempo). Cabe en datos móviles.
- **Lo crítico es la latencia y la estabilidad, no el caudal.** Cada turno suma un viaje de ida y vuelta sala ↔ Cloudflare ↔ casa (unos 30–100 ms en una red buena) a los 0,5–1 s medidos en local. Las pérdidas de paquetes en un wifi saturado causan cortes. Lleva de respaldo el hotspot del celular.

## Riesgos de la sala

- **Eco:** con los parlantes del auditorio, la voz del tutor puede volver por el micrófono y activar «retomar la palabra». `echoCancellation` está activado, pero no es fiable con parlantes de sala. Usa un micrófono de solapa o una diadema con micrófono, y saca el sonido del tutor por la consola de la sala.
- **PC de casa:** encendido, sin suspensión, con los modelos cargados y alguien que pueda reiniciarlo si hace falta.

## Incidente: falta de memoria en la GPU

**Qué pasó (2026-12-08).** En una prueba por el túnel, dos prácticas terminaron en `recoverable_error`. El túnel no registró errores. El servicio de voz devolvió 500 por `torch.OutOfMemoryError` en la GPU física 0, donde están Cohere y el reconocedor fonético: 12 veces en `/fonetica/libre` y 3 en `/asr`.

**Causa.** La GPU tenía ~0,5 GB libres: Gemma 13,6 GB, el servicio de voz 2,1 GB y LibreOffice 0,1 GB. Mientras el estudiante hablaba, la API pedía la IPA en vivo de **todo** el audio acumulado del turno cada 0,8 s. La memoria de wav2vec2 crece con la duración, y una de las prácticas tuvo un turno de 28,8 s (probablemente porque el micrófono no detectó silencio con dos personas en la sala). Los turnos de 2–7 s de la práctica anterior no fallaron.

**Cambios.**
- Se retiró la IPA en vivo (`phonetics.partial`): la interfaz ya no la mostraba desde que se quitó la banda IPA. La fonética se calcula una vez, al cerrar el turno ([orchestration.py](../../habla/orchestration.py)).
- La caché KV de llama-server pasa a q8_0 ([servidores.sh](../../servicios/servidores.sh)). Libera ~1,5 GB por GPU con el mismo contexto de 8192 tokens. La calidad D-20 medida con q8_0: P 0,916 / R 0,983 (f16: 0,921 / 0,983). No se volvió a medir la política del tutor (D-19).

| VRAM | GPU 0 | GPU 1 |
| --- | --- | --- |
| Antes (f16, con LibreOffice) | 15,8 GB de 16,3 | 15,7 GB de 16,3 |
| Después (q8_0), tras un recorrido completo | 14,1 GB de 16,3 | 14,1 GB de 16,3 |

## Verificación

| Comprobación | Resultado |
| --- | --- |
| `uv run --locked pytest`, con `test_public_origin_for_tunnel` nuevo: valida el formato de la variable; sin ella, el host público da 400; con ella, el host y el origen públicos se aceptan en HTTP y en el WebSocket (`stream.ready`); otro origen da 403 y otro host da 400; el WebSocket con otro origen se cierra | 52 pasan (2026-12-08) |
| `npm test` y `npm run build` | 8 pasan; build correcto (el aviso de `"use client"` de react-router es anterior) |
| `vite preview` con `HABLA_PUBLIC_ORIGIN` en un puerto libre: host público → 200 en `/practica` y `/capture-worklet.js`; otro host → 403 «Blocked request» | Correcto |
| Túnel real (*quick tunnel*, cloudflared 2026.12.0) con la API en modo `real`: por la URL pública, `health` responde `mode: real`, cargan `/practica` y `/capture-worklet.js`, y el WebSocket se acepta con el origen del túnel y se rechaza con otro | Correcto (2026-12-08) |
| Recorrido completo con micrófono por la URL del túnel | Correcto (2026-12-08): Nicolás y un compañero, desde la casa. Pendiente repetirlo desde la red del auditorio o con datos móviles. |
| Tras los cambios del incidente: `uv run --locked pytest` (la prueba de fonética comprueba que no se pide IPA durante el turno), `compileall` de `servicios` y recorrido real `servicios/recorrido.py` con caché q8_0 | 52 pasan; recorrido completo (apertura, 5 turnos, cierre, 3 temas con repeticiones e informe), sin errores ni falta de memoria; latencia p50 899 ms (n = 5; el primer turno, 2,6 s, tras reiniciar los servidores) |
| Tras fusionar `origin/ivan/s08-ipa-contexto` (referencia IPA y panel fonético, merge `072a349`): `uv run --locked pytest`, `npm test`, `npm run build`, `compileall` de `servicios`, `test_pronunciation` y `servicios/voz/test_comparacion` (con el entorno de `venv-voz`; `data/apr/.venv` no está en este PC) | 64, 13, 11 y 5 pasan; build correcto (2026-12-09) |
| Recorrido real `servicios/recorrido.py` tras la fusión, con el túnel abierto | Completo: fonética en los 5 turnos, 3 temas con repeticiones e informe; latencia p50 934 ms (n = 5); ~2,2 GB libres por GPU al final (2026-12-09) |
| Práctica con micrófono por la URL del túnel tras la fusión, con el panel fonético de Ivan | Correcto (2026-12-09), Nicolás. Pendiente repetirlo desde la red del auditorio. |
