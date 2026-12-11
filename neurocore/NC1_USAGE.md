# NeuroCore 0.1 — candidata funcional interna (11/12/2026)
Estado: NC1 PASS técnico/funcional local. [Cierre y evidencia](../evidence/NC1_closure_20261211.md). Código [core_v01.py](core_v01.py); Python 3.13.5 verificado, dependencias internas E01/CR3/CR7 y biblioteca estándar. Sin LLM, cuerpo, mundo ni integración Nilo. No publicación externa.
## Ejemplo mínimo
```python
from neurocore.core_v01 import Core, demo_config
brain = Core(demo_config(4), seed=7)
brain.observe({"X0": 255}, brain.tick + 1)
brain.advance()
action = brain.decide()
brain.consequence(1)       # opcional: evento público de resultado 0/1/2
brain.feedback(1)          # valor externo; -1, 0, +1
saved = brain.snapshot()
peer = Core(brain.config, seed=0)
peer.restore(saved)
assert peer.snapshot() == saved
```
CLI: `python -m neurocore.core_v01` desde raíz. Demo entrena una asociación elemental, prueba restauración e imprime JSON. No hace falta entrenar desde un checkpoint externo.
## Contrato de uso
Config inmutable con NeuronSpec/SynapseSpec, dos IDs de salida, índices plásticos excitatorios, entradas byte, predictor opcional, exploración cr3 .25 o uniform (P). Límite 128 neuronas/512 aristas, 256 filas predictivas, restore 256 KiB, advance hasta 10k ticks por llamada. Cada observe exige tick siguiente, advance activa dinámica y no crea observación nueva, decide exige observación nueva y no pendiente; último vector público es clave predictiva con acción. No información oculta. Una decisión pendiente; consequence una vez por decisión entrenable, predictor EMA informativo, no lee resultado futuro. feedback(None) no cierra ni aprende, feedback(0) evento válido cierra sin update de pesos; finish_without_feedback cierra sin feedback, no deshace consecuencia ya observada. set_learning(False) sólo sin pendiente; sigue actividad, decide greedy sin traza ni consumo RNG. Para sondas predictivas, predict(event,action) no muta. Snapshot completo JSON versionado con SHA256 (no autenticación), restaurar con misma configuración; valida dominio y transaccionalidad en casos probados. inspect copia. Instancias separadas, no memoria compartida.
Límites: configuración manual, dos acciones, refuerzo entero -1/0/+1, predicción tres outcomes, no crédito multiacción ni memoria posicional general, no representación autónoma; A de NC0 no soportada por el perfil base validado. No reclamar ventaja sobre tabla, aprendizaje continuo ilimitado, seguridad exhaustiva, RAM de hardware ni gates históricos. No ABI Nilo.
## Reproducibilidad
`PYTHONPATH=. python experiments/nc1_archive.py restore evidence/NC1/compact.b64 /tmp/nc1_restore`
`PYTHONPATH=. python experiments/nc1_check.py /tmp/nc1_restore`
No repetir campañas cerradas sin pregunta justificada. Pruebas T/F/P documentadas en [contrato](../protocols/NC1.md), [preflight](../protocols/NC1_preflight.md) y cierre.
