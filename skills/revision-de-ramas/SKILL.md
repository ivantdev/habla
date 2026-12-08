---
name: revision-de-ramas
description: Pauta para revisar una rama del repositorio antes de integrarla o de abrir su pull request. El revisor solo lee y ejecuta pruebas; entrega un informe con estado, aporte, dependencias, riesgos, pruebas y criterios.
---

# Revisión de ramas

Pauta para un agente revisor (Claude Code, Codex u otro). Se usa antes de integrar una rama en otra y antes de abrir un pull request.

## Reglas

- **Solo lectura.** No edites archivos, no hagas commits, no cambies de rama en el árbol de trabajo de otra persona. Para leer otra rama usa `git show <rama>:<ruta>`, `git diff` o un `git worktree` temporal que borres al terminar.
- **Ejecuta las pruebas reales** que la rama documenta. Si una prueba necesita GPU, modelos o servicios que no están disponibles, dilo y no la marques como aprobada.
- **No inventes resultados.** Distingue lo comprobado de lo que solo se lee en la documentación.
- Comunica en español. Cita archivos como `ruta:línea`.

## Pasos

1. `git fetch --all` y calcula la distancia a `main`: `git rev-list --count main..<rama>` y `<rama>..main`. Mira si tiene pull request (`gh pr list --head <rama>` si `gh` está autenticado).
2. Lee los commits (`git log main..<rama>`) y el diff resumido (`git diff --stat main...<rama>`).
3. Lee los archivos que aporta, priorizando código y documentación de decisiones.
4. Identifica dependencias: modelos, GPU y VRAM, puertos, variables de entorno, entornos virtuales y licencias.
5. Si se va a integrar en otra rama, prueba el merge sin tocar el árbol: `git merge-tree --write-tree <destino> <rama>` y anota los conflictos.
6. Ejecuta las pruebas en un worktree temporal.
7. Relaciona el trabajo con las specs (`docs/specs/`) y sus criterios.

## Informe

Entrega un informe con estas secciones:

- **Estado:** último commit, distancia a `main` y pull request.
- **Qué aporta:** archivos y funciones reutilizables para el objetivo de la revisión, y lo que queda fuera.
- **Dependencias:** modelos, GPU y VRAM, puertos, variables de entorno, entornos y licencias (por ejemplo XEUS es CC-BY-NC-SA, KoelLabs es AGPL con acceso HF y Speak & Improve no permite publicar cifras ni usar sus datos en material de enseñanza).
- **Riesgos de integración:** conflictos, contratos que cambia y archivos de módulos de otra persona.
- **Pruebas:** comandos ejecutados y su resultado literal (aprobadas, fallidas u omitidas y por qué).
- **Criterios de spec:** IDs que toca y si quedan comprobados.
- **Recomendación:** integrar, integrar con cambios (cuáles) o no integrar.
