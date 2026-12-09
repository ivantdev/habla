# Reproducción del tutor y Bluetooth

**Fecha:** 2026-12-08. **Rama:** `ivan/s08-ipa-contexto`. Diagnóstico solicitado por Ivan sobre D-21. Referencias: RF-03, RNF-01, S05-RF-03/05 y C-04. Cambio de frontend de B propuesto para revisión; no integrado en la rama de Nicolás. Estas pruebas no acreditan por completo S05-CA-03/05 ni calidad perceptiva del TTS.

## Defecto reproducido y corrección

El servicio devuelve PCM s16le mono a 24 kHz, igual que C-04. El navegador creaba un `AudioContext` a la frecuencia predeterminada del dispositivo y un `AudioBufferSourceNode` nuevo por cada frame de 20 ms. Cuando esas frecuencias diferían, Chromium convertía cada buffer por separado y aparecían discontinuidades en sus bordes. No había un error de duración o de interpretación del PCM.

`Practice.jsx` crea ahora el contexto a **24 kHz**. Los buffers del tutor tienen la misma frecuencia que el contexto; la conversión a la frecuencia del dispositivo ocurre sobre la salida del contexto, sin reiniciarse cada 20 ms. Se conservan el protocolo, el margen de reproducción, la interrupción y los modelos. El worklet de captura ya convierte desde la frecuencia real del contexto a 16 kHz.

## Evidencia ejecutada

- `/salud` informa `tts_rate=24000`. Una muestra de Libra/Nina, sintetizada mediante `/tts` a 24 kHz, dura 7,04 s, tiene pico absoluto 0,709 y ninguna muestra saturada. Texto: «I totally get that. The options can be overwhelming sometimes. Do you usually let someone else decide?». Esto comprueba esa muestra, no todas las salidas del modelo.
- Chromium, `OfflineAudioContext`, **el método real `FixtureStream.playFrame`**, PCM anterior y cabeceras C-04 válidas: comparación de frames consecutivos con un único buffer del mismo audio, ambos desde 80 ms. Error RMS relativo a la señal: **−31,04 dB a 44,1 kHz**, **−48,09 dB a 48 kHz** y **−219 dB a 24 kHz**. Diferencia absoluta máxima a 24 kHz: `1,17e-10`. No es una medición de calidad perceptiva, Bluetooth ni salida física.
- Confirmación independiente con un tono de 437 Hz: reproducir buffers de 480 muestras frente al tono completo permite reproducir el defecto sin modelos ni datos de sesiones. A 24 kHz ambas salidas coinciden; a 44,1/48 kHz difieren en las uniones. Para repetir, renderizar cada variante con `OfflineAudioContext(1, longitud, frecuencia)` y comparar sus `getChannelData(0)`; crear siempre los buffers de origen a 24 kHz.
- Chromium con `new AudioContext({sampleRate: 24000})`: frecuencia efectiva 24 kHz; `Microphone.start()` con dispositivo simulado entrega 30 frames de 640 bytes en aproximadamente 600 ms, conservando PCM de entrada a 16 kHz. No se grabó el micrófono físico.
- `npm test`: los 3 archivos existentes aprobados. `npm run build`: aprobado, con las advertencias existentes de `use client` en dependencias. No se repite `pytest` porque este cambio solo afecta a la creación del contexto en el navegador.

Los arneses y el WAV se generaron en `/tmp`, fuera de Git. No se descargaron modelos ni se modificó la configuración de audio del sistema. Recargar la página y abrir una práctica nueva permite usar el contexto corregido.

## Bluetooth: diagnóstico separado

Ivan confirma que utiliza el micrófono de sus auriculares Bluetooth. Una consulta de solo lectura al sistema detecta WH-1000XM4, entrada y salida Bluetooth predeterminadas y perfiles A2DP/AAC, HFP/mSBC y HFP/CVSD disponibles. En el instante consultado estaba activo A2DP; **no se observó el perfil durante una práctica** ni se cambió a la fuerza. No se guardan direcciones Bluetooth en este documento.

Abrir el micrófono de un auricular Bluetooth Classic puede cambiar el dispositivo del perfil de reproducción A2DP al de llamadas HFP, reduciendo el ancho de banda. [Sony documenta la pérdida de calidad con HFP/HSP para los WH-1000XM4](https://helpguide.sony.net/mdr/wh1000xm4/v1/en/contents/TP0002752820.html). [Microsoft documenta la selección de HFP al abrir la entrada y el remuestreo según el perfil](https://learn.microsoft.com/en-us/windows-hardware/drivers/bluetooth/bluetooth-classic-audio). No se generaliza a todos los dispositivos: [LE Audio compatible puede mejorar la reproducción con micrófono activo](https://support.microsoft.com/en-us/windows/hardware/bluetooth/configuring-bluetooth-le-audio-quality-settings-on-windows-11).

El contexto a 24 kHz elimina la conversión por frame del navegador, pero **no recupera frecuencias perdidas por el perfil Bluetooth**. La aplicación usa el micrófono predeterminado que entrega `getUserMedia`; no selecciona dispositivos por nombre ni cambia perfiles del sistema. Mantiene la captura durante la conversación para permitir retomar la palabra (D-21); liberarla y reabrirla entre frases podría cambiar perfiles repetidamente e impedir esa interrupción. Al terminar o salir se detienen las pistas.

Falta una comparación humana de la misma voz con: cable/USB, Bluetooth con micrófono del computador o externo, y Bluetooth con su propio micrófono. La segunda condición debe usar un micrófono independiente **sin otra aplicación manteniendo abierto el del auricular**. Registrar dispositivo, navegador, perfil activo y latencia audible; `AudioContext.sampleRate` no identifica el códec Bluetooth ni mide su latencia. No se considera verificada la compatibilidad física Bluetooth ni se atribuye todo el sonido metálico al navegador o al perfil. La escucha subjetiva y posibles diferencias propias de Libra/Nina quedan pendientes.
