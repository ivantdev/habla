# Propuesta de siguiente experimento — calibrador ligero de GOP

**Estado, 2026-12-05:** experimento local autorizado expresamente por Ivan tras aclarar coste y duración, implementado y ejecutado. Regresión logística y árboles pequeños sobre APR congelados; cero servicios de pago. **No se adopta:** las variantes probadas no mejoran conjuntamente precisión y recall frente a GOP al excluir hablantes. [Resultados, tiempos y decisión](CALIBRADOR-LIGERO-RESULTADOS.md).

El [plan](../ROADMAP.md) reserva el clasificador entrenado para la iteración 2 y exige compararlo con GOP antes de adoptarlo. Ivan autorizó adelantar este experimento en el módulo de C; no modifica el plan general ni sustituye el acuerdo de integración A/B/C. Se mantiene el MVP en inglés y anclas.

## Experimento concreto propuesto

1. Mantener los modelos acústicos congelados y la partición existente. Preparar únicamente los doce hablantes de entrenamiento reservados, con ZIPs/hashes/licencia registrados. No mover hablantes entre particiones.
2. Extraer de los logits ya definidos características GOP: posterior del sonido esperado, razones frente a competidores, duración, discrepancia con reconocimiento libre y contexto fonético. No usar como entrada la percepción, tiempos humanos, L1, identidad ni etiqueta del error.
3. Entrenar **un calibrador pequeño**, comenzando por regresión logística regularizada con identidad del sonido esperado. No ajustar los cientos de millones de parámetros del reconocedor ni entrenar un LLM. Ajustar la regularización y el umbral exclusivamente en validación.
4. Comparar en las mismas 900 muestras contra GOP global y por sonido: precisión, recall, FR, cobertura, incertidumbre e IC por hablante. Mantener la meta oficial de 0,70; declarar si no se alcanza o si se logra con detecciones insuficientes. Revisar por L1 y contra la guía RNF-06.
5. Adoptarlo solo si mejora la base con evidencia y revisión. Si no mejora, conservar los resultados y el perfil de GOP. La prueba final y SpeechOcean762 siguen reservados hasta congelar el motor y la calibración.

## Alcance y salida revisable

El cambio quedaría en el módulo experimental de C: script, dependencias fijadas, manifiesto, pesos locales ignorados por Git y tabla comparativa. La integración real de S08 seguiría detrás de C-05 y de los gates pendientes de anclas, validez y criterio pedagógico. No se modifica ningún módulo de A/B.

No se promete que una regresión logística alcance una cifra. Es la siguiente hipótesis acotada que permite aprender de los errores reales con los datos ya previstos, en lugar de descargar muchos reconocedores adicionales.
