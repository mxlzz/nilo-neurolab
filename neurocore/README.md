# Neurocore — referencia funcional v2

Estado: R0.3 PASS técnico (07/12/2026), [cierre](../evidence/R0_3_closure_20261207.md). Dos variantes: FIR-SHARED-RECENT (predeterminada, lector compartido) y CTX-RECENT (control contextual). Algoritmo RLS de P1.1, sin cambio de ecuación; encoder y partición temporal diseñados. No constituye arquitectura neuronal integrada ni integración Nilo.

## Uso mínimo

Desde raíz del repositorio con Python3.13.5/NumPy2.3.5 (entorno verificado OpenBLAS0.3.30, 1 hilo; otras versiones no verificadas):

```python
from neurocore.reference import Reference

core = Reference()
core.warmup((1, 1.0, 0.0, 1.0))
core.observe((-1, 1.0, 0.0, 1.0))
tick, score, action = core.decide()
# El llamador proporciona recompensa escalar inmediata si existe.
core.finish(tick, reward=0.5)
core.observe((1, 0.0, 1.0, 1.0))
tick, score, action = core.decide()
core.finish(tick, reward=None)  # actividad sin actualización de aprendizaje
saved = core.snapshot()
restored = Reference()
restored.restore(saved)
```

Entrada x=(s,u1,u2,1), s +/-1, u unitario, floats finitos; lag interno de s, warmup sin acción. Observar, decidir y finalizar exactamente en ese orden. Una acción +/-1, score clipped [-1,1], empate numérico +/-1e-10 inclusivo elige +1; no redondear score. Reward None ausencia, 0 evento válido; rango [-.85,.85]. No feedback retrasado, no acción externa forzada, no multitarea concurrente. Snapshot bytes JSON canónico v2 con checksum (no autenticación), solo EMPTY/READY; no acepta v1 o variante/config diferente. No persistir snapshot durante fase pendiente. Cada instancia independiente. No API oficial de Nilo.

La regresión comprobó 16/16 cintas P1.1, 1,622,016 decisiones, 960 checkpoints y 18,800 arrays originales; max error score 2.220446049250313e-16, w/P max diferencia0 en checkpoints; 6,238 diferencias históricas de acción todas dentro del margen, 0 diferencias vs política v2 aplicada a score archivado. No significa igualdad exacta de acciones históricas, ni generalización fuera de P1.1. Recompensa antisimétrica invertible r=a*z; no crédito temporal, exploración o consecuencias causales. La separación FIR es impuesta, no aprendida; P puede malcondicionarse bajo exposición prolongada desigual. No garantía hardware/portabilidad indefinida. T01/T02 fixtures técnicos, no auditoría de seguridad. Logical READY FIR195B/CTX139B, snapshot fixture608/486B; no RAM de dispositivo. 

Ver [contrato R0](../protocols/R0.md), [política v2](../protocols/R0.2.md), [raw](../evidence/R0_3/result.json), [resumen](../evidence/R0_3/summary.json). No ejecutar tests sobre nuevos mundos ni repetir sin decisión justificada. Licencia raíz/gobernanza pendientes, no redistribución externa autorizada.
