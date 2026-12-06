# Detector ligero sobre APR congelados — resultados

**Fecha:** 2026-12-05. **Responsable:** Ivan (C). **Decisión:** conservar GOP como base experimental. El entrenamiento pequeño es barato, pero estas variantes no ofrecen una mejora suficiente para incorporarlas al MVP. [Código y comandos](../../spikes/phonetic-evaluation/README.md#detector-ligero-local-entrenado), [evidencia con hashes](results/s01-light-detector-evidence.json), [métricas oficiales](METRICS.md).

Ivan autorizó explícitamente el experimento tras aclarar tiempos y presupuesto: **cero gasto, todo local**. Se adelanta esta comparación de la iteración 2 dentro del módulo de C. No se modifica ningún módulo de A/B ni el contrato del producto.

## Qué se entrenó

Dos detectores CPU sobre las salidas acústicas de XLSR y PhoneticXEUS congelados: regresión logística regularizada y árboles con histogramas. No se ajustaron los pesos de los APR ni se entrenó un LLM. KoelLabs y Phonoryx no intervienen en estas características.

- Regresión logística: C = 0,01 / 0,1 / 1, máximo 500 iteraciones, clases equilibradas; 2.300 características tras codificación. Todos los ajustes convergieron.
- Árboles: 15 / 31 hojas, 150 iteraciones, learning rate 0,08, regularización L2 = 10, mínimo 100 muestras por hoja y clases equilibradas. Sin separación aleatoria interna para early stopping. Quince características numéricas/categóricas; categorías aprendidas exclusivamente de entrenamiento.
- Entradas: fonema esperado/contexto, hipótesis acústicas libres agrupadas, posterior GOP/razón, discrepancia, amplitud de picos CTC y distancia temporal entre motores. No se usan L1, identidad, percepción humana, tiempos humanos ni etiqueta del error como características. Los picos CTC no representan duraciones fonéticas exactas.
- Etiquetas: desviación canónica anotada en L2-ARCTIC, no una valoración nueva de comprensión. La salida es una señal para revisar; no identifica de forma validada el sonido producido ni expresa confianza calibrada.

Los protocolos están fijados en [logística](../../spikes/phonetic-evaluation/detector_protocol.json) y [árboles](../../spikes/phonetic-evaluation/detector_hist_protocol.json). La variante de árboles se definió después del resultado negativo de logística; la tolerancia de calibración 0,80, después de observar el resultado de árboles/0,70. **Son exploraciones sucesivas de la misma validación**, declaradas así; no una evaluación independiente.

## Datos y separación

L2-ARCTIC v5.0 del mismo mirror/revisión del [protocolo original](../../spikes/phonetic-evaluation/protocol.json): `chikingsley/l2-arctic-release-v5.0`, revisión `cc02fd37197966e5de11ad737f7affd577c61992`, licencia CC BY-NC 4.0 conservada localmente. ZIPs verificados contra SHA-256 LFS. XLSR mantiene revisión `2c733782da5604684829819a5eb744c193fe9398` (Apache 2.0) y XEUS `ed64f14aeb0e903a80a825cf67a079aa8f93d3ac` (CC BY-NC-SA 4.0); se mantienen sus condiciones de uso académico/no comercial cuando corresponda.

| Partición | Hablantes | Grabaciones / oportunidades |
| --- | --- | ---: |
| Entrenamiento | ASI, BWC, EBVS, HJK, HQTV, MBMPS, NCC, RRBI, SKA, THV, YBAA, YDCK | 1.799 / 59.608 |
| Validación | ABA, ERMS, HKK, LXC, PNV, SVBI | 900 / 29.757 |
| Prueba reservada | NJS, TLV, TNI, TXHC, YKWK, ZHAA | No descargada ni inferida |

Cero hablantes compartidos. Se excluyen inserciones humanas de las oportunidades esperadas, como en GOP; no se declara medida su detección. Validación conserva 4.373 errores y 25.384 unidades correctas. Ambos modelos cubren todas las oportunidades, sin fallos de extracción ni exclusiones por acústica inválida.

Dos archivos de YDCK (`arctic_a0209`, `arctic_a0272`) declaran límites de la capa auxiliar IPA que exceden el tiempo global. Se leyeron los fonemas originales de `phones`, comprobando sus límites, sin editar fuentes ni mover tiempos para favorecer la alineación. Sus hashes y el motivo quedan registrados en el informe de extracción.

## Comparación que decide la adopción

En cada fold, los pesos se entrenan solo con los doce hablantes de entrenamiento; se eligen capacidad y umbral con cinco voces de validación y se evalúa la sexta. Selección: máximo recall sujeto a precisión objetivo; al menos veinte detecciones en tres voces de calibración. Si no se alcanza, se registra la mejor precisión soportada. La meta oficial sigue siendo 0,70, incluso en el estudio de tolerancia 0,80.

| Método | TR | FR | FA | TA | Precisión | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GOP conservador previo | 227 | 97 | 4.146 | 25.287 | 70,1 % | 5,2 % |
| Logística, calibración 0,70 | 381 | 221 | 3.992 | 25.163 | 63,3 % | 8,7 % |
| Árboles, calibración 0,70 | 588 | 316 | 3.785 | 25.068 | 65,0 % | 13,4 % |
| Árboles, calibración 0,80 | 201 | 74 | 4.172 | 25.310 | 73,1 % | 4,6 % |

IC 95 % por bootstrap de hablantes, 2.000 réplicas: logística P 53,5–76,8 %, R 6,3–12,4 %; árboles/0,70 P 53,0–78,3 %, R 9,8–18,9 %; árboles/0,80 P 66,2–83,5 %, R 2,8–7,1 %. No se recalibra dentro de cada réplica. Seis voces dan incertidumbre amplia.

Al seleccionar umbral y medir en las mismas seis voces, las cifras más optimistas son 70,0 % / 9,0 % (logística), 70,3 % / 13,4 % (árboles) y 80,2 % / 4,4 % (árboles conservadores). Se registran como `in_sample`, **no** como rendimiento en un hablante excluido.

La logística y los árboles/0,70 aumentan detecciones pero incumplen precisión. Árboles/0,80 alcanza 0,70 en el agregado excluido, a cambio de menor recall que GOP. Ninguno cumple ambos requisitos de adopción; tampoco se alcanza el objetivo técnico exploratorio de recall 20 %. No se atribuye significación a diferencias pequeñas ni se elige un ganador por los resultados de prueba.

## Sesgos y límites

Con árboles/0,70, precisión por voz/L1: árabe 51,2 %, chino 79,6 %, hindi 80,5 %, coreano 47,1 %, español 64,7 %, vietnamita 84,8 %. Es evidencia de variación importante; un hablante por L1 impide separar identidad y lengua. Los desgloses de las tres variantes se conservan en la evidencia.

No se auditó completamente la exposición previa de los checkpoints a los datos públicos. La separación por hablante corresponde a este entrenamiento local y no demuestra ausencia de contaminación previa. Las etiquetas de desviación de L2-ARCTIC no equivalen automáticamente a errores que dificultan comprensión (RNF-06). Tampoco se midió aquí el efecto de sustituir referencias canónicas por G2P en las cinco anclas del proyecto.

## Coste y consecuencia para el MVP

Las familias completas tardaron aproximadamente **1,0 s y 1,4 s de ajuste en CPU**, con cuatro hilos, incluyendo todas las capacidades candidatas de cada familia. Extraer antes las características necesitó la RTX 5090; ese trabajo, las descargas y la preparación no están incluidos en esos segundos. Los tiempos completos de ajuste/selección, paquetes, plataforma y pesos quedan en los informes locales. No se cobró ni envió audio a ningún servicio.

El resultado acota el problema: entrenar este detector no consume horas de GPU, pero estas características/datos no bastan para una corrección confiable y de amplia cobertura. **No se conecta el detector a la demo ni se sustituye GOP.** La web existente sigue siendo un banco de reconocimiento IPA, no un corrector certificado. Se conserva el trabajo reproducible para evitar repetir esta hipótesis.

Para acercar el MVP a uso real, la prioridad sigue en validar sus cinco anclas y las diferencias que afectan comprensión con B/C, comprobar referencias/alineación y permitir abstenciones explícitas. Aumentar tamaño del modelo o endurecer tolerancias, por sí solo, no queda respaldado como solución por este experimento.

## Evidencia y criterios

Se aporta evidencia a **S01-CA-01** (manifiesto, hashes, particiones), **S01-CA-02** (selección, conteos y meta no inventada), **S01-CA-03** (comparación local con GOP; API excluida por presupuesto) y pruebas de conservación de denominadores relacionadas con **S08-CA-04**. No se declaran cumplidos S01-CA-04 (prueba final), S01-CA-05 (latencia del producto), S01-CA-07 ni S08-CA-07 (validación pedagógica). El experimento no integra las interfaces bloqueadas por S01-P-01/S08-P-01.
