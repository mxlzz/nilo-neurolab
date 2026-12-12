# NeuroCore 1.0 — API interna y contrato de consumidor
Candidata interna NC5.0, 12/12/2026. [Cierre y evidencia](../evidence/NC5_0_closure_20261212.md). Único punto de entrada soportado para nueva aplicación: `from neurocore.api_v1 import Config, NeuroCore, API_VERSION, SNAPSHOT_VERSION`. El algoritmo subyacente RelativeCore FULL permanece exacto respecto de 0.3/0.4. No release público; licencia raíz no resuelta. Fuente y dependencias en [manifiesto](NEUROCORE_1_MANIFEST.json). Entorno probado Python3.13.5/NumPy2.3.5, stdlib + NumPy; no instalar nada por defecto ni asumir compatibilidad numérica exacta en otro entorno.
## Ejemplo ejecutable
Desde raíz del repositorio, con dependencias ya presentes:
```bash
PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python examples/neurocore_v1_example.py
```
Salida comprobada: API 1.0 action b tick 1475 restored exactly. El ejemplo usa 128 experiencias con recompensa externa; no es respuesta preprogramada del núcleo. Véase [código](../examples/neurocore_v1_example.py).
## Configuración y estado
Config(families:tuple, cues:tuple, actions:tuple, depth:int=8): dos familias de tokens binarios, dos acciones discretas, 1..24 consultas, profundidad2..8; nombres strings únicos dentro de cada tupla, longitud1..64 caracteres. Inmutable y compartible como valor, no compartir estado mutable. NeuroCore(config,seed:int>=0): una instancia por individuo, su propio RNG, estado y parámetros. Misma config/seed y cinta determinista permiten continuidad exacta en entorno probado. Config no es genoma ni parámetros adquiridos. Reloj local inicia0; physical_ticks=2*tick; tick/seed sin cota semántica.
## Operaciones públicas
| Operación | Contrato |
|---|---|
| config, tick, physical_ticks | Lectura; reloj local por instancia |
| observe(("token",family,bit),tick+1) | bit entero0/1; un tick; permitido si no ready; con pending conserva crédito capturado |
| observe(("cue",cue),tick+1) | Captura características antes de avance; sólo idle, queda ready |
| decide() | Sólo ready; devuelve nombre de acción; aprendizaje activo abre una pendiente, congelado vuelve a idle; no avance |
| advance(n=1) | n entero0..10000, no ready; dinámica activa sin token; n ticks |
| consequence(value) | entero0..2, pendiente y learning True, una vez; predictor/encoder/selector se actualizan |
| feedback(reward=None) | -1/0/+1 entero actualiza valores de decisión pendiente y cierra; None no-op, no cierra |
| finish_without_feedback() | Cierra pendiente sin update de valor, no revierte consecuencias ya observadas |
| set_learning(enabled) | bool estricto, sólo idle; False conserva dinámica, sin consecuencia ni reward nuevo ni RNG de exploración |
| predict(cue,action) | 3 probabilidades del predictor de consecuencias, sobre memoria actual antes de cue; lectura, no intervención |
| representation() | 3 probabilidades de encoder sobre retardos actuales, no condicionada a acción/cue |
| memory_values() | (tuple de retardos firmados, latch firmado o0 si ausente); lectura |
| inspect() | dict por valor de versiones, relojes, gate, lag,h,learning,status idle/ready/pending, consequence_received, selector_evidence, bytes de arrays, neuronas/aristas, filas modelos/predictor |
| parameter_digest() | Hash de parámetros/filas relevantes, no del estado completo |
| snapshot(), restore(str) | Estado completo serializado, restauración transaccional validada para casos probados |

Operaciones inválidas esperadas ValueError, no contrato de transacción frente a fallos internos de cómputo. Los métodos de observación y avance validan reloj y estado. El consumidor debe respetar orden y no acceder a `_core`, forzar acciones, editar pesos o usar brazos/lesiones de investigación. No es API de seguridad frente a código hostil. No acción pendiente simultánea; si no habrá reward usar finish_without_feedback. Consequence y reward son señales distintas, opcionales, no proporcionar target/etiquetas del evaluador.
## Persistencia y recuperación
Formato NC3.1-exp, JSON canónico, checksum integridad (no autenticación), límite entrada8MiB; sólo snapshots de confianza. Crear nueva instancia con misma Config y restaurar; seed del constructor queda sustituida por snapshot. Ready y pending incluidos, recuperación permite entregar consecuencia/reward posterior exactamente una vez según estado. El consumidor debe coordinar durabilidad del snapshot con eventos externos (atomic replace y su propio identificador de evento); el core no gestiona disco ni entrega de eventos. Compatibilidad exacta17/17 snapshots 0.3/0.4 comprobada; no conversor de0.1/NC2 ni control, no garantía otros builds. Una nueva instancia por individuo. Intercalado serial exacto probado; no multihilo concurrente.
## Alcance medido y pendientes
- Asociación/adquisición adicional/revisión: PASS local B8/8, Q7/8 (fallo contextual caso3), no universalidad.
- Posición de 2/4/8, retención activa, gate, memoria mixta y predictor: PASS local8/8; un bit persistente selectivo y hasta ocho bits retardados, no memoria episódica abierta. Crédito de una pendiente, no G05 global.
- Representación/transferencia/reorganización: 8/8 en dos familias de funciones artificiales y holdout de combinaciones; nuevas consecuencias permiten reorganización sin nuevos rewards. No semántica, dominio abierto ni aprendizaje sin experiencia.
- J7/8 (XOR3/4 MUX4/4); NC2 global parcial; NC3.1 caso5 transferencia rápida negativo histórico. No sustituye gates científicos, ni fidelidad H.
- NC4: cuatro pares, ocho individuos con experiencias distintas y ejecuciones exactas. NC5: compatibilidad17, cuatro configs frontera y dos instancias intercaladas; no toda combinación científica validada.
- NC5 a128 instancias, asignación trazada incremental ~37.8kB nuevo/~91kB entrenado, snapshot stress24.4kB, mediana amortizada0.08365ms/tick y0.88257ms/decisión; no RSS individual, concurrencia ni garantía de otro host. 
## Reproducibilidad y entrega
Desde raíz, auditoría offline sin nuevos entrenamientos: `PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python experiments/nc50_audit.py <directorio-copia-de-evidencia-NC5_0>` (copiar los gzip/fixture/summary/resources sin audit.json, que se crea en modo exclusivo). Evidencia [manifest](../evidence/NC5_0/manifest.json). Archivos fuente exactos en manifiesto de consumidor; no construir distribución pública, elegir licencia ni instalar dependencias automáticamente. 
Para una futura integración, el consumidor deberá definir un adaptador neutral de estímulos binarios, consultas, dos acciones, consecuencias y refuerzos, reloj y política de snapshots, verificar requisitos reales de capacidad antes de ampliar API. El núcleo no contiene mundo, cuerpo, motivación, lenguaje ni LLM. No se ha conectado Nilo; integración real y modificaciones en otros repos requieren aprobación separada.