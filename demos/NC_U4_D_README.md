# NeuroCore — NC-U4-D · prototipo interno

No es un producto publicado ni una integración con Nilo. Contiene un candidato U4-C intacto, una instancia entrenada en tres dominios y una interfaz de experimentación de alcance limitado.

## 1. Verlo sin instalar nada

Abrí **NeuroCore_NC-U4-D.html** en Edge, Chrome o Firefox. Elegí selección contextual, memoria temporal o navegación; elegí una observación y consultá la decisión. Los registros son sondas reales del primer caso candidato después de las tres fases de entrenamiento y de un avance sin refuerzo. La página offline no ejecuta Python ni aprende, reproduce datos auditados.

## 2. Ejecutar el núcleo localmente

Requisitos: Python 3 y NumPy (entorno verificado Python 3.12.16, NumPy 2.3.5, Linux). No se empaquetan intérprete ni dependencias. En Windows se incluyó un arranque de diagnóstico y compatibilidad de importación para la ausencia del módulo POSIX `resource`; no se verificó en un equipo Windows real.

- Extraé el ZIP completo.
- En Windows, ejecutá **START_NEUROCORE.bat**. Si no encuentra Python con NumPy, no instalará nada.
- Alternativamente, en la raíz extraída ejecutá `python -m demos.ncu4d_local serve delivery`.
- Abrí **http://127.0.0.1:8765/**. Cerrá con Ctrl+C en la consola. Si el puerto está ocupado, añadí `--port 8766`.
- La API escucha sólo en loopback. Cada consulta restaura una copia del checkpoint y realiza inferencia auténtica por los tres puertos; no escribe ni modifica el checkpoint ni recibe nuevos premios. Ofrece las 32 situaciones finitas verificadas, no edición libre del entorno, entrenamiento en vivo ni control de Nilo.

## 3. Reproducir la validación (Linux con NumPy)

Desde la raíz extraída:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=. python experiments/ncu4d.py resultados_nuevos
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=. python experiments/ncu4d_audit.py resultados_nuevos
PYTHONPATH=. python demos/ncu4d_demo.py build resultados_nuevos otra_entrega
```

Los directorios de resultados deben ser nuevos. Esta reproducción es un banco local, no un ensayo independiente ni autorización de nuevas campañas. El repositorio fuente sigue siendo GitHub; la evidencia original y sus hashes se conservan en el manifiesto canónico.
 
## Capacidad y límites

En el banco, una misma instancia activa aprende selección contextual, uso de una observación previa y navegación cardinal 3×2 con retorno terminal. Usa nueve IDs registrados progresivamente, tres esquemas de observación y el mismo núcleo U4-B/U4-C. La memoria temporal es un buffer diseñado de un frame, no un encoder aprendido; la navegación no demuestra planificación general ni mundo físico. No hubo prueba de interferencia en representaciones compartidas, escalabilidad poblacional, percepción abierta o integración. Sin publicación, licencia nueva ni promesa de producto final.

El banco y la auditoría aritmética fueron satisfactorios (4/4 casos candidatos y 4/4 controles); las 32 consultas del servidor y los comportamientos JS offline/live fueron contrastados. El ensayo gráfico de Chromium no se completó: el ejecutable estaba ausente en el entorno. La prueba JS sustituta verifica contenido e interacción en un DOM modelado, no renderizado, accesibilidad ni aspecto final en un navegador real.

Fuente: https://github.com/mxlzz/nilo-neurolab
