# NeuroCore 0.3 — candidata interna de alcance limitado
La implementación congelada NC3.1 es `neurocore.relative_core.RelativeCore` en brazo FULL. No confundir candidata con release estable o integración. [Evidencia](../evidence/NC3_1_closure_20261212.md); NC2 global parcial; no modificar NC1/0.1.
Python 3.13.5, NumPy 2.3.5 verificados. Config: dos familias de entrada y dos acciones discretas (tuplas de strings únicos, 1–64 caracteres), 1..24 cues, depth 2..8. Ensayo científico depth8/24 cues; fixture depth2 y otra configuración, no validar toda combinación. Semilla int no negativo. Un evento por tick, token binario, cue seguido de decide, una decisión pendiente; consequence discreta 0..2 y reward -1/0/+1 opcional. No identificar la tarea con etiquetas privadas ni suministrar target.
```python
from neurocore.relative_core import RelativeCore, Config
cfg = Config(("left","right"), ("query",), ("a","b"), 4)
brain = RelativeCore(cfg, seed=17)
brain.observe(("token","left",1), brain.tick+1)
brain.observe(("token","right",0), brain.tick+1)
brain.observe(("cue","query"), brain.tick+1)
action = brain.decide()
brain.consequence(1) # consecuencia pública real si existe
brain.feedback(1)    # ejemplo de refuerzo externo; no un objetivo entregado
snapshot = brain.snapshot()
peer = RelativeCore(cfg, seed=0)
peer.restore(snapshot)
assert peer.snapshot() == snapshot
brain.set_learning(False) # solo sin evento/decisión pendiente
brain.advance(64)         # dinámica activa, no congelar reloj
```
Ejemplo de API, no entrenamiento ni garantía de conducta. `feedback(None)` no cierra; `finish_without_feedback()` cierra explícitamente; consequence y feedback son operaciones distintas. Sondas con learning False, no consequence/feedback ni forcing; inspect/predict/representation para lectura. Snapshot JSON con versión NC3.1-exp, checksum no autenticación y restore transaccional con misma configuración/brazo. No prometer compatibilidad hacia atrás, seguridad frente a entradas hostiles exhaustiva, crédito solapado, acciones continuas ni capacidad ilimitada. No compartir instancia mutable entre individuos. OLD/DIRECT/RESET/WINDOW son controles, no perfiles desplegables certificados. NC4 pendiente.
Auditoría offline sin repetir campaña: descomprimir ocho case*.json.gz y copiar summary.json a un directorio nuevo; desde raíz PYTHONPATH=. OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python experiments/nc31_audit.py <directorio>. Requiere que audit.json no exista en destino. No usar reservas ni repetir cohorte por rutina.