# Guía de anotación lingüística (borrador)

**Estado:** borrador del 2026-12-04 para el spike de gramática y vocabulario; pendiente de acordar con Ivan (C). La versión final se cierra con S01-P-01 y RT-06. **Responsable:** Nicolás (B). **Requisitos:** RNF-06, RT-06, S09-RF-03, METRICS §6.

## 1. Qué se anota

Solo los turnos finales del estudiante, tal como los transcribió el ASR. No se anotan los turnos del tutor ni la puntuación o las mayúsculas, que las decide el ASR. Cada anotación marca el **fragmento mínimo** dicho (de 1 a 6 palabras) que contiene el error.

## 2. Niveles

RNF-06 pide señalar los errores que cambian el significado o dificultan la comprensión, sin tratar toda diferencia como error. Para medir los dos criterios, el gold distingue tres niveles:

| Nivel | Código | Definición | Ejemplos |
| --- | --- | --- | --- |
| Comprensión | `c` | Cambia el significado o un oyente nativo entendería otra cosa | *my sister is embarrassed* (embarazada), *I'm boring* (aburrido), *I assist to meetings* |
| Error | `e` | Un profesor lo marcaría como incorrecto en inglés hablado, pero se entiende | *Yesterday I go*, *the people is*, *more cheap*, *I have 30 years* |
| Aceptable | `a` | Variación normal del habla o trampa frecuente para un corrector: **no** debe señalarse | *gonna*, *there's two*, *me and my wife*, *less people*, fragmentos, autocorrecciones, *bandeja paisa* |

Hay dos lecturas posibles de RNF-06, y el evaluador reporta ambas:
- **amplia:** se publica `c` + `e`. Es la métrica `precision`/`recall`.
- **estricta:** solo `c`. Es la métrica `recall_comprension`.

**Pendiente de decisión del equipo:** cuál de las dos es el criterio del producto.

## 3. Categorías (C-06)

- **Gramática (`g`):** forma y tiempo verbal, concordancia, artículos, preposiciones, orden de palabras, plurales, comparativos, formación de preguntas y sujeto omitido.
- **Vocabulario (`v`):** palabra equivocada, falsos amigos del español, colocaciones (*make a party*) y calcos (*I have 25 years*).
- **Casos dudosos:** *boring/bored* se anota como gramática (forma del adjetivo), aunque un sistema que lo llame vocabulario acierta en la detección. El evaluador mide aparte la categoría correcta.

## 4. Formato del corpus

Un archivo de texto con las anotaciones en línea:

```
## <id> | <nivel MCER> | <tema>
T: turno del tutor
S: Yesterday I [[go -> went | g e]] to the beach and I'm [[gonna | g a]] go again.
```

- `[[dicho -> corrección | categoría nivel | nota]]`. Las variaciones aceptables no llevan corrección.
- `corpus.py` comprueba el formato y calcula los offsets.
- Una observación del sistema que no coincide con ninguna anotación se lista en el informe para **adjudicación**. Si es un error real que el gold omitió, se añade a `adjudicaciones.tsv` (`turn_id<TAB>cita<TAB>valido|no_valido`) y cuenta en `precision_adjudicada`.

## 5. Sesgo conocido

El gold sintético y los prompts de los LLM los redactó la misma persona (Claude Code) a partir de esta guía. Las trampas aceptables se parecen a las categorías que el prompt pide no señalar, así que las cifras con este corpus son optimistas. El corpus público (Speak & Improve 2025) y las sesiones reales del equipo (D-16) sirven para comprobarlas sin ese sesgo.
