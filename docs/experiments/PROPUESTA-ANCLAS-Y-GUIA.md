# Propuesta para revisión B/C — anclas y guía fonética

**Estado:** borrador experimental de Ivan, 2026-12-05. No reemplaza el catálogo de B, no está aprobado ni conectado a sesiones. Pendientes S02-P-01, S01-P-01 y S08-P-01. Se prepara para avanzar mientras se confirman las frases definitivas. [Resultados y limitaciones](EVALUACION-FONETICA-INICIAL.md).

## Cinco frases candidatas

| ID provisional | Texto | Contrastes que revisar |
| --- | --- | --- |
| draft-a1 | Please leave the blue plate beside the yellow cup. | /l/, /p/, vocales largas/cortas; `cup` frente a `cub` |
| draft-a2 | I think three thin books are on the third shelf. | /θ, t, ð, d/; `thin` frente a `tin` |
| draft-a3 | She sees seven small ships near the beach. | /s, z, ʃ, ɪ, iː/; `ships` frente a `sheep` requiere considerar número/contexto |
| draft-a4 | David bought a very big bag for the trip. | /v, b, æ, ɪ, ɹ/; referencias de consonantes y vocales |
| draft-a5 | Please put these red pens in the black box. | /p, z, ð, ɛ, æ/; grupos consonánticos y finales |

Son frases originales de trabajo. Sus IDs/versiones definitivos, la secuencia esperada, variantes aceptables y referencias estadounidenses corresponden al catálogo de B/C. El inventario se debe revisar completo antes de congelar: una frase que contenga un sonido no garantiza que el evaluador lo distinga. No se seleccionan exclusivamente los sonidos que dieron mejores cifras en validación.

eSpeak NG 1.52.0 está disponible localmente y permite obtener una **referencia esperada**, por ejemplo:

```sh
espeak-ng -q -v en-us --ipa=1 'Please leave the blue plate beside the yellow cup.'
```

Esto no observa la voz del estudiante. No se usa como transcripción de lo producido ni como aprobación de pronunciación. La segmentación/variantes de eSpeak deben contrastarse con el inventario del modelo y con la revisión humana; las referencias habladas se preparan cuando B confirme el TTS.

## Guía mínima propuesta para RNF-06

Etiquetar cada oportunidad con una de estas decisiones, conservando audio/intervalo, palabra, sonido esperado, percepción humana y motivo:

1. **Diferencia aceptable:** acento comprensible, reducción habitual, alófono o variante dialectal. No genera corrección. Revisar explícitamente schwa átona, flap estadounidense y fusión cot/caught. La referencia estadounidense no convierte otros acentos en errores.
2. **Error sustentado:** sustitución u omisión perceptible que cambia la palabra/forma relevante o dificulta comprenderla en su contexto. La mera diferencia IPA no basta. Una confusión de par mínimo es un candidato para escuchar, no una etiqueta automática.
3. **Incierto/no evaluable:** sonido o alineación insuficientes para juzgar. Registrar cobertura excluida con motivo, sin contarlo como acierto. No pedir repetir una frase solo porque su pronunciación sea incorrecta.

La pérdida de sonoridad en /z/ no se marca automáticamente como error: puede seguir siendo comprensible. Lo mismo aplica a /θ/ realizado de otra manera. Los señalamientos del corpus L2-ARCTIC, incluidos `*`, no sustituyen estas decisiones pedagógicas.

El motor puede señalar una diferencia acústica; el informe solo puede convertirla en observación usando una regla revisada de la guía. Hasta validar el diagnóstico acústico, evitar afirmaciones como «pronunciaste X»: conservar el sonido esperado y el tramo que requiere revisión. Si ninguna diferencia supera la política, informar que no hay observaciones sustentadas; no afirmar pronunciación perfecta.

## Revisión necesaria antes de integrar

- B/C confirman los textos, la cobertura y las variantes de cada unidad; asignan versión de anclas y de guía.
- Escuchan casos de acento comprensible y errores perceptibles con el texto fijo, junto con ejemplos donde los modelos discrepan. Documentan su acuerdo y los límites de un único anotador si no hay doble revisión.
- Preparan muestras válidas, silenciosas, truncadas, con ruido y de texto distinto. Incluyen pronunciaciones incorrectas pero evaluables para medir falso inválido. Una lectura con un error léxico/fonético aislado no se equipara automáticamente a leer otra frase.
- C recalibra con validación, comprueba tiempos/evidencia de las anclas y congela motor, validez y calibración antes de tocar prueba. A revisa recursos/publicación y B consume el contrato de validez.

Este borrador permite concretar la discusión sin modificar módulos ajenos. No cierra los gates ni marca criterios satisfechos.
