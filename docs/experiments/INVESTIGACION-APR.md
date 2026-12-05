# Investigación de reconocimiento fonético automático (SPEC-01)

**Fecha de consulta:** 2026-12-05. **Responsable:** Ivan (C). **Estado:** investigación documental y propuesta de experimentos; no es la selección del motor ni ADR-002. La ejecución posterior y sus límites están en los [resultados iniciales](EVALUACION-FONETICA-INICIAL.md).

**Trazabilidad:** [SPEC-01](../specs/SPEC-01-experiments-and-evaluator-selection.md), [SPEC-08](../specs/SPEC-08-phonetic-evaluation.md), RF-06, RNF-03, RNF-06, RNF-11, RNF-14 y RT-02/03/04/07 de los [requisitos](../REQUIREMENTS.md). El protocolo vigente es [METRICS.md](METRICS.md); el [plan por iteraciones](../ROADMAP.md) conserva inglés, evaluación de anclas y GOP para la primera integración, según [C-09](../architecture/CONTRACTS.md).

## 1. Recomendación para las pruebas

Probar primero una base **Wav2Vec2Phoneme + alineación + GOP**, como pide el plan; contrastarla fuera de línea con **PhoneticXEUS**, **HuPER-Recognizer** y **ZIPA-CR**. Añadir **KoelLabs XLSR English 01** si se dispone de acceso y se resuelve la auditoría de sus datos de entrenamiento. Son candidatos complementarios: cobertura multilingüe, fidelidad a los sonidos producidos, especialización en inglés y eficiencia.

La preferencia de investigación es PhoneticXEUS para explorar cobertura amplia; para el producto aún no hay ganador. HuPER merece una comparación específica en inglés, y ZIPA sin `ns` ofrece una alternativa con pesos CC BY 4.0. La elección depende de precisión de detección, falsos señalamientos de acento, cobertura y recursos medidos en las GPU del proyecto, además de las licencias indicadas más abajo.

Investigar más idiomas no amplía el MVP: el idioma practicado sigue siendo inglés. Atender a estudiantes de muchas lenguas maternas y evaluar muchas lenguas objetivo son capacidades diferentes. No hace falta exigir a un estudiante que su L1 esté entre los idiomas de entrenamiento para permitirle practicar inglés; sí hace falta medir cómo responde el evaluador a su pronunciación.

## 2. Qué modelo necesitamos realmente

La búsqueda usa APR, *automatic phoneme recognition*, *phone recognition* (PR), *automatic phonetic transcription* (APT) y *speech-to-IPA*. Conviene distinguir estas tareas:

| Tarea | Entrada → salida | Papel en ¡Habla! |
| --- | --- | --- |
| ASR | Audio → palabras | Transcripción de conversación; no demuestra cómo se pronunció cada sonido |
| G2P | Texto → pronunciación canónica | Referencia esperada; no observa la voz del estudiante |
| PR/APT | Audio → sonidos reconocidos, frecuentemente IPA | Hipótesis de lo producido y evidencia acústica |
| Alineación forzada | Audio + secuencia conocida → intervalos | Localiza sonidos esperados; por sí sola no demuestra que se produjeran correctamente |
| GOP / detector | Evidencia acústica + referencia → puntuación/decisión calibrada | Detecta posibles errores por sonido |
| Filtro pedagógico | Diferencia + contexto + guía → observación justificable | Evita penalizar acentos comprensibles, según RNF-06 |

IPA es una notación compartida, no un inventario idéntico en todos los modelos. Una transcripción fonémica puede omitir diferencias alofónicas; una fonética intenta conservar realizaciones concretas. Tampoco una cadena IPA garantiza reconocimiento estrecho, tonos, acento léxico ni ausencia de sesgo. [PRiSM](https://arxiv.org/html/2601.14046v2) distingue fidelidad fonética de utilidad posterior y muestra que algunos sistemas normalizan la señal hacia secuencias probables.

No usar ASR → G2P para construir el supuesto sonido observado: podría convertir tanto una pronunciación correcta como una incorrecta en la misma referencia. G2P sí sirve para construir lo esperado a partir de las anclas, con variantes aceptables revisadas por B/C.

## 3. Panorama de modelos

Los tamaños son aproximados. Las licencias son las declaradas por las fichas/repositorios consultados, no una auditoría completa de su procedencia. Antes de ejecutar se deben fijar revisión y términos del artefacto exacto. El número de idiomas distingue entrenamiento, preentrenamiento y transferencia cuando las fuentes lo permiten; no equivale a calidad garantizada por idioma.

| Familia / artefacto | Cobertura y salida | Acceso / licencia declarada | Interés y límite para el proyecto |
| --- | --- | --- | --- |
| [PhoneticXEUS](https://huggingface.co/changelinglab/PhoneticXeus) (`changelinglab/PhoneticXeus`, ≈600 M) | Ficha: ajuste en 70+ idiomas; IPA y logits CTC por frame; evaluación publicada en 100+ idiomas | CC BY-NC-SA 4.0; código de carga personalizado | Candidato multilingüe prioritario; restricción no comercial y memoria/latencia por medir |
| [HuPER-Recognizer](https://huggingface.co/huper29/huper_recognizer) (≈300 M) | WavLM-Large CTC; audio 16 kHz → **ARPAbet**, no IPA nativo | MIT en la ficha | Contraste fuerte para inglés; conversión documentada a IPA no amplía su inventario |
| [KoelLabs XLSR English 01](https://huggingface.co/KoelLabs/xlsr-english-01) (≈300 M) | Inglés con diversidad de acentos; 79 símbolos IPA; logits y ejemplo de tiempos CTC | AGPL-3.0; archivos con aceptación de condiciones de acceso | Especializado en pronunciación; entrenamiento declarado incluye L2-ARCTIC y SpeechOcean |
| [ZIPA-CR / ZIPA-CR-NS](https://github.com/lingjzhu/zipa) (64 M small, ≈300 M large) | Multilingüe; IPA, CTC; exportaciones ONNX FP32/FP16/INT8 | Código MIT; pesos **CC BY 4.0 sin `ns`**, **CC BY-NC-SA 4.0 con `ns`** | Alternativa de eficiencia; comparar variantes por separado y verificar fidelidad a la señal |
| [POWSM](https://huggingface.co/espnet/powsm) / [POWSM-CTC](https://huggingface.co/espnet/powsm_ctc) | Multilingüe; reconocimiento de sonidos y otras tareas; IPA con tokens delimitados | CC BY 4.0; ESPnet | Preferir CTC para el primer contraste acústico; la ruta autorregresiva puede priorizar patrones lingüísticos |
| [Wav2Vec2Phoneme XLSR-53](https://huggingface.co/facebook/wav2vec2-xlsr-53-espeak-cv-ft) y [LV-60](https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft) (≈300 M) | Ajustados para etiquetas fonéticas multilingües; CTC; 16 kHz | Apache-2.0 | Base práctica para GOP y para reproducir comparaciones publicadas; no confundirlos con encoders sin cabeza fonética |
| [Allophant](https://huggingface.co/kgnlp/allophant) (≈300 M) | Entrenado en 34 idiomas, incluido inglés/español; fonemas y atributos articulatorios | Apache-2.0 | Interesante para transferencia a inventarios nuevos; requiere su biblioteca y evaluación específica de errores L2 |
| [MultIPA](https://huggingface.co/ctaguchi/wav2vec2-large-xlsr-japlmthufielta-ipa1000-ns) | Ajuste en siete idiomas; IPA, wav2vec2 CTC | Sin model card/licencia visible en el checkpoint consultado | Referencia histórica relevante; permisos pendientes antes de usar los pesos |
| [CommonPhone](https://huggingface.co/pklumpp/Wav2Vec2_CommonPhone) (≈300 M) | Seis idiomas, incluido inglés/español; 101 símbolos IPA + blank; 16 kHz | CC0-1.0 en la ficha | Alternativa sencilla de cobertura acotada; resultados propios no prueban detección de errores de estudiantes |
| [wav2vec2 XLS-R TIMIT de vitouphy](https://huggingface.co/vitouphy/wav2vec2-xls-r-300m-timit-phoneme) (≈300 M) | Ajustado en inglés/TIMIT; salida fonética CTC | Apache-2.0 | Control inglés accesible; el 7,996 publicado figura como **CER** en su ficha, no precisión de detección ni evidencia multilingüe |
| [WhIPA / LoWhIPA](https://github.com/jshrdt/whipa), p. ej. [whipa-base-cv](https://huggingface.co/jshrdt/whipa-base-cv) (72,6 M) | Whisper adaptado a IPA; la variante CV usa siete idiomas con etiquetas G2P | Apache-2.0 en esa ficha; revisar cada variante | Comparación de arquitectura opcional; salida generativa y ausencia de posteriors CTC dificultan mantener el mismo GOP |
| [Allosaurus](https://github.com/xinjli/allosaurus) | Reconocimiento universal; salida de sonidos IPA; selección/restricción de inventario | Código GPL-3.0; términos de pesos concretos por comprobar | Control histórico; «2000+ idiomas» no demuestra entrenamiento ni precisión validada en todos ellos |
| [BranchShine-CR](https://huggingface.co/nikhilnavas/branchshine-cr) (25,4 M) | CTC de **caracteres** IPA; ficha: 142 etiquetas de idioma; sin tonos ni acento léxico | CC BY-NC-SA 4.0 para código/pesos | Candidato compacto exploratorio; checkpoint liberado distinto del de la comparación principal del artículo |

Para ZIPA, los artefactos concretos de interés son [large-crctc-500k](https://huggingface.co/anyspeech/zipa-large-crctc-500k) y [small-crctc-ns-700k](https://huggingface.co/anyspeech/zipa-small-crctc-ns-700k). No trasladar licencia o resultados de uno al otro. El [artículo ZIPA](https://aclanthology.org/2025.acl-long.961/) documenta entrenamiento multilingüe con IPAPack++ y sus límites sociofonéticos.

El [repositorio de PhoneticXEUS](https://github.com/changelinglab/PhoneticXeus) anuncia una corrección de inferencia del 2026-09-20: versiones anteriores cargaban pesos de autocondicionamiento sin aplicarlos. Verificar esa ruta en la revisión elegida; un mismo nombre de modelo con código distinto puede producir resultados distintos.

El [repositorio de MultIPA](https://github.com/ctaguchi/multipa) identifica finés, húngaro, japonés, maltés, griego, polaco y tamil como idiomas de entrenamiento. Esto no equivale a siete idiomas de uso obligatorio ni demuestra calidad uniforme fuera de ellos.

Whisper, XLS-R, WavLM, HuBERT, MMS o XEUS **sin ajuste/cabeza apropiados** no son automáticamente transcriptores IPA. La capacidad ASR multilingüe de una familia tampoco certifica que un checkpoint fonético suyo conserve esa cobertura.

## 4. Qué dicen las métricas publicadas

La tabla 1 del [artículo PhoneticXEUS, v1](https://arxiv.org/html/2603.29042v1) permite una comparación bajo una misma evaluación PRiSM. Son resultados de sus autores, no mediciones de ¡Habla!:

| Modelo de la publicación | PFER medio: inglés con acentos ↓ | PFER medio: multilingüe ↓ |
| --- | --- | --- |
| PhoneticXEUS | 10,6 % | 17,7 % |
| ZIPA-CTC-NS | 10,6 % | 19,0 % |
| W2V2P-XLSR53 | 10,8 % | 21,0 % |
| HuPER-Recognizer | 10,8 % | 28,2 % |
| POWSM | 17,5 % | 18,7 % |

PFER mide errores de rasgos fonéticos; **no es PER, exactitud ni precisión de detección de errores**. No convertir 10,6 % PFER en «89,4 % de pronunciaciones bien evaluadas». La publicación marca exposición de algunos modelos a conjuntos de evaluación e incertidumbre de datos; estas cifras no certifican particiones independientes para nuestro experimento. Tampoco identifican necesariamente la revisión actual del Hub.

KoelLabs declara aproximadamente 19 % PER y 3 % FER con su propia agregación, además de entrenamiento con datos humanos diversos. Esas cifras de su [ficha](https://huggingface.co/KoelLabs/xlsr-english-01) no se agregan a la tabla anterior como si FER y PFER compartieran definición y protocolo.

La conclusión para ¡Habla! es experimentar con más de una familia. No se puede escoger el detector por el menor error de transcripción publicado, ni por descargas, antigüedad o cantidad de idiomas.

## 5. Sesgos y fidelidad acústica

Hay dos problemas distintos: reconocer mal una realización y reconocerla bien pero clasificarla injustificadamente como error. Debemos medir ambos.

- **Normalización hacia la pronunciación esperada.** El [estudio de KoelLabs sobre supervisión humana y G2P](https://arxiv.org/html/2606.16019v1) encuentra que escalar etiquetas canónicas G2P puede perjudicar robustez entre dialectos. Es una razón para inspeccionar etiquetas y errores reales, no para descartar automáticamente todo modelo entrenado con G2P.
- **Dependencia del contexto aprendido.** [PRiSM, §6.1](https://arxiv.org/html/2601.14046v2) utiliza sonidos sustituidos por silencio y observa diferencias entre familias en reconstrucción de secuencias. Propuesta: incluir silencios y fragmentos enmascarados como controles; que un modelo emita IPA no prueba que haya voz suficiente.
- **Cobertura desigual.** El [estudio de sesgos de WhisperIPA y ZIPA](https://arxiv.org/html/2606.11639v1) encuentra disparidades por acento y otros grupos según el conjunto. Usa referencias G2P, por lo que mezcla errores del modelo y distancia respecto a una referencia canónica. No demuestra que PhoneticXEUS, HuPER o KoelLabs estén libres de sesgos ni que un modelo sea superior en toda población.
- **Inventarios restrictivos.** Convertir ARPAbet a IPA no permite distinguir sonidos ausentes de ARPAbet. Restringir toda salida al inventario estadounidense también podría ocultar sustituciones del estudiante. Comparar salida libre y restricciones documentadas, conservando variantes aceptables.

Para RNF-06, una diferencia de acento comprensible no será un error solo por diferir de la referencia estadounidense. Las anotaciones públicas de «desviación» tampoco garantizan equivalencia con «dificulta comprensión». B/C deben revisar esa correspondencia y versionar la guía; ninguna distancia IPA decide por sí sola la relevancia pedagógica.

En validación se propone informar, junto a las métricas obligatorias, falsos rechazos `FR/(FR+TA)`, cobertura no evaluada y resultados por L1, sonido y tipo de error; por edad/género solo cuando existan metadatos y muestra suficiente. Mostrar denominadores e incertidumbre, incluyendo grupos pequeños. Son análisis propuestos, no un nuevo umbral de aceptación ni una afirmación de equidad ya comprobada.

## 6. Datos y solapamiento con entrenamiento

| Fuente | Confirmado documentalmente | Antes de experimentar |
| --- | --- | --- |
| [L2-ARCTIC oficial](https://psi.engr.tamu.edu/l2-arctic-corpus/) | 24 hablantes, seis L1: árabe, mandarín, hindi, coreano, español y vietnamita; alrededor de 150 enunciados anotados por hablante; CC BY-NC 4.0; acceso mediante formulario | Obtener versión y licencia del paquete, inventario real de archivos y anotaciones; auditar hablantes/modelos. Usar anotación humana, distinguiéndola de alineaciones automáticas |
| [speechocean762 / OpenSLR 101](https://www.openslr.org/101/) | 5000 frases de inglés L2 mandarín; niños y adultos; cinco evaluadores; **CC BY 4.0** en la fuente oficial | Comprobar conteos de hablantes, particiones, escalas y agregación del paquete. Mantener `error = 0` y sensibilidad `≤ 1` según METRICS |

La separación local por hablante es necesaria, pero no elimina la exposición previa de un checkpoint. KoelLabs declara L2-ARCTIC y SpeechOcean en entrenamiento: se requieren sus listas exactas de hablantes/enunciados y las del benchmark. Si el solapamiento es desconocido, etiquetar el resultado como **exposición desconocida**; si está confirmado, como **expuesto**. Ninguno sustenta generalización a hablantes nuevos sin una prueba independiente. Auditar también el resto de candidatos; no asumir ausencia de solapamiento por falta de mención en una ficha.

Si no queda una prueba independiente equivalente para un candidato, reportar la limitación y evaluar si hace falta otro conjunto público con permisos y etiquetas adecuadas, antes de fijar el protocolo. No utilizar el conjunto de prueba para elegir candidatos o ajustar umbrales. Las sesiones del equipo quedan separadas y no permiten afirmar desempeño con acento colombiano.

## 7. Protocolo propuesto para la siguiente tarea

Este orden desarrolla SPEC-01; todavía no ejecuta sus criterios ni reemplaza METRICS.

1. **Inventario reproducible y permisos (S01-CA-01, S01-P-01).** Registrar por candidato ID, revisión SHA, archivos y hashes, licencia de pesos/código/datos, inventario de salida, frecuencia de muestreo y datos conocidos de entrenamiento. Registrar acceso pendiente a KoelLabs y Azure. Guardar modelos y audios fuera del repositorio. Revisar el código personalizado antes de cargarlo, fijando su revisión.
2. **Particiones antes de resultados (RT-03).** Propuesta para L2-ARCTIC: dos hablantes por L1 para entrenamiento/desarrollo, uno para validación y uno para prueba, sin fijar aún IDs. Confirmar compatibilidad con las particiones previstas y con exposición previa; no declarar independencia sin esa auditoría. Congelar manifiestos antes de evaluar. El conjunto de prueba se reserva para una única evaluación final del sistema elegido.
3. **Comprobación técnica en desarrollo.** Cargar primero Wav2Vec2Phoneme XLSR-53 y validar audio mono a 16 kHz, símbolos, logits, blank y offsets. Probar después PhoneticXEUS, HuPER y ZIPA; KoelLabs según acceso. Esta comprobación usa una muestra de desarrollo, nunca prueba. Fallos de carga o símbolos no soportados se registran.
4. **Reconocimiento y detección por separado.** Medir PER contra sonidos anotados y, como diagnóstico secundario, PFER con implementación fijada. Después medir GOP + umbral contra etiquetas de error. Añadir reconocimiento libre frente a referencia como contraste. Mantener comparaciones que aíslen el cambio de modelo del cambio de detector.
5. **Calibración solo en validación (S01-CA-02).** Elegir el umbral con mayor recall que conserve precisión ≥ 0,70. Si no existe, reportar la mayor precisión y la meta incumplida; sin detecciones la precisión es indefinida. Informar TR/FR/FA/TA, precisión, recall, F1, curva PR y precisión de diagnóstico cuando exista sonido observado. Bootstrap al 95 % remuestreando hablantes, según METRICS.
6. **Validez y sesgos (S01-CA-06, S08-CA-03/07).** Silencio, truncado, ruido, texto distinto, acentos comprensibles y muestras evaluables con errores. La última debe seguir siendo válida. Separar invalidez acústica, incertidumbre del detector y diferencia pedagógicamente aceptable. Desgloses por L1 y sonido con sus conteos.
7. **Recursos (S01-CA-05, RNF-02).** Medir carga fría/caliente, p50/p95/máximo, fallos, factor de tiempo real, RAM y pico de VRAM. Registrar GPU, controlador, CUDA, PyTorch, precisión numérica y tamaño/duración de lotes. Medir cada GPU disponible y convivencia con voz/LLM cuando exista esa ruta; el tamaño de pesos no determina por sí solo la memoria de inferencia.
8. **Congelar y decidir (S01-CA-04).** Comparación Azure si hay acceso; modelo, detector, inventario, calibración y guía congelados antes de prueba. Registrar decisión preliminar/final en ADR-002 según G1/G3. Un cambio posterior de motor impide atribuir diferencias del historial al aprendizaje sin verificar compatibilidad.

Una vez descargados los artefactos se documentarán los comandos realmente ejecutados y sus versiones. No se proporciona un comando supuesto de benchmark: todavía no existe un runner del proyecto.

## 8. Comparación con Microsoft

[Microsoft documenta](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/how-to-pronunciation-assessment) evaluación `en-US` con granularidad `Phoneme`, alfabeto `IPA`, tiempos `Offset`/`Duration` y candidatos `NBestPhonemes`. Por tanto hay una ruta documentalmente plausible para RT-02/RT-04; no está limitada necesariamente a una nota global. Las capacidades por fonema no son idénticas para todos los idiomas admitidos por el servicio.

Queda por verificar con una llamada autorizada: acceso, región/SDK, respuesta real, errores representables, equivalencia de inserciones/omisiones, latencia y costo. Sus puntuaciones no se interpretarán como probabilidades calibradas ni se compararán directamente con GOP sin adaptación. No se ejecutó ninguna llamada de pago ni se envió audio. Cualquier futura ruta externa debe cumplir el consentimiento correspondiente antes de habilitarse.

## 9. Encaje técnico con SPEC-08

Propuesta para texto conocido, conservando las interfaces `Evaluator.validateAnchor` y `Evaluator.analyze` y el DTO `PhoneticResult` de [C-05](../architecture/CONTRACTS.md):

```mermaid
flowchart LR
    A[Audio autorizado del ancla] --> P[Modelo acústico y logits]
    T[Texto conocido y variantes revisadas] --> E[Sonidos esperados]
    P --> L[Alineación y puntuación GOP]
    E --> L
    P --> O[Hipótesis de sonidos observados]
    L --> D[Umbral calibrado y guía pedagógica]
    O --> D
    D --> R[PhoneticResult: cobertura y evidencia]
```

- **GOP es un método, no un checkpoint.** Documentar fórmula, alineador y tratamiento de blank. Los posteriors CTC tienen picos: promediar todos los frames o usar solo argmax como confianza no constituye una evaluación calibrada. El [trabajo de Cao et al. sobre GOP/CTC](https://www.isca-archive.org/interspeech_2024/cao24b_interspeech.pdf) motiva evaluar alineación y manejo de inserciones/omisiones explícitamente. Una alineación forzada canónica no las identifica por sí sola.
- **Inventario versionado.** Preservar tokens originales y tabla de normalización/mapeo; distinguir un fonema, un carácter Unicode y un token del modelo. No borrar diacríticos o fusionar sonidos para mejorar artificialmente las métricas. Eliminar únicamente diferencias de notación justificadas. Tokens desconocidos se declaran, no se convierten silenciosamente.
- **Tiempos verificables.** Los picos/emisiones CTC no son límites acústicos perfectos. Conservar escala temporal y desplazamientos de remuestreo, padding y segmentación; verificar contra anotaciones antes de producir evidencia con `start_ms/end_ms`. Si no se puede sustentar una unidad, registrar cobertura `not_evaluated` con motivo.
- **Evidencia completa.** Conservar oportunidades sin error y unidades excluidas, no solo errores. `observed_sound` queda ausente cuando el método no permite estimarlo. Registrar `evaluator_version`, `calibration_version`, `anchor_set_version`, método y umbral. La confianza del ASR conversacional y la del detector no son intercambiables.
- **Primera integración.** Solo anclas y perfil C-09; validez separada de corrección y análisis fuera del ciclo conversacional. Mantener las decisiones operativas de A y las interfaces de B. Conversación libre, recortes y clasificador entrenado siguen el plan de iteraciones; no se adelantan por incorporar otro reconocedor.

## 10. Estado de decisiones y verificación

**Confirmado por documentación del proyecto:** inglés en el MVP, referencia estadounidense sin penalizar toda diferencia de acento, evaluación desde audio, GOP para la primera integración, precisión objetivo 0,70 en validación, prueba separada por hablante y evidencia versionada.

**Propuesto en esta investigación:** orden de candidatos, comparación separada PR/detección, auditoría de exposición y desgloses adicionales. **Pendiente:** motor elegido, licencia revisada del artefacto descargado, particiones definitivas, guía pedagógica con Nicolás, fórmula GOP, calibración de validez, acceso Azure y resultados en GPU. S01-P-01 y S08-P-01 siguen abiertos en los aspectos que requieren experimentos/acuerdos.

Se consultaron fichas oficiales, repositorios de autores, artículos y documentación de Microsoft; se contrastaron licencias declaradas y tareas de salida. Esto **no satisface** aún S01-CA-01..07 ni S08-CA-01..07: faltan manifiestos descargados, inferencias, calibración y evidencia de integración. No se modifican sus casillas de aceptación.
