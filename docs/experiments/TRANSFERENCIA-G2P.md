# Transferencia de texto a referencia fonética — SPEC-01 / SPEC-08

**Fecha:** 2026-12-05. **Estado:** auditoría fuera de línea; no aceptación ni integración. Complementa los [resultados iniciales](EVALUACION-FONETICA-INICIAL.md) y comprueba el cambio desde las referencias canónicas de L2-ARCTIC hacia texto nuevo. [Código y comando](../../spikes/phonetic-evaluation/README.md#transferencia-del-texto-a-la-referencia-fonética).

Se ejecutó eSpeak NG 1.52.0, voz `en-us`, con separación explícita de fonemas. El texto enviado mediante `--stdin` termina en salto de línea: se reprodujo que omitirlo cambia `time` a /tɪm/ y `game` a /ɡæm/ en esta instalación. Hay una prueba con el ejecutable real para evitar esa regresión. Se quitan marcas de estrés según el alcance del experimento, se preservan diftongos y se descomponen tokens compuestos mediante el inventario existente; no se inventan correspondencias para sonidos desconocidos.

| Comprobación sobre validación | Resultado |
| --- | ---: |
| Transcripciones procesadas | 900 |
| Referencias completamente mapeadas | 887 |
| Referencias con sonido no soportado `/ʔ/` | 13 |
| Referencias exactamente iguales a la secuencia canónica | 164 |
| Distancia de edición en las 887 referencias mapeadas | 1.646 / 29.240 fonemas canónicos |
| Alineaciones CTC completadas con esas referencias | 887 / 887 |

Se reutilizaron los logits del XLSR fijado en el protocolo; no se descargó ni utilizó prueba. La distancia **compara dos referencias**, no mide reconocimiento ni detección de errores. Las diferencias incluyen reducciones, variantes dialectales y errores de G2P: requieren revisión. Que exista una alineación tampoco prueba que sus intervalos o su referencia sean correctos. No se transfieren etiquetas humanas a unidades diferentes para fabricar métricas.

Las cinco [anclas propuestas](PROPUESTA-ANCLAS-Y-GUIA.md) se pudieron mapear completas, con 30, 28, 26, 27 y 29 unidades respectivamente. Sus IPA y secuencias provisionales quedan en la [evidencia reproducible](results/s01-g2p-transfer-evidence.json). No constituyen las referencias definitivas del catálogo ni cuentan con aprobación B/C.

**Decisión técnica:** antes de congelar cada ancla, revisar y versionar su referencia esperada y sus variantes. Un fallo de mapeo es una limitación de la referencia/motor, no una pronunciación incorrecta ni un intento inválido del estudiante. La validez y los umbrales anteriores se deben volver a comprobar con las referencias aprobadas; estas ejecuciones no prueban su transferencia automática. Esta auditoría aporta evidencia parcial para S01-CA-02 y S08-CA-01/04, sin cerrar los gates S01-P-01/S08-P-01 ni los criterios de integración.
