# Referencia de transiciones causales R2.1
Estado: referencia funcional local verificada en [R2.1](../evidence/R2_1_closure_20261207.md). Q90 primaria; MC90 y MODEL90 controles funcionales; Q00 control negativo de propagación. Separada de [FIR/CTX v2](README.md). Sin integración con Nilo.

```python
from neurocore.transition_reference import TransitionReference
m = TransitionReference("Q90", seed=123)  # ejemplo de uso, no cohorte experimental
m.observe(0)
t, scores, a = m.decide(explore=True)
# El llamador ejecuta a y observa su sucesor público; aquí ejemplo de protocolo.
next_s = 2 + int(a == 1)
m.finish(t, 0.0, next_s, False)
m.observe(next_s)
t, scores, a = m.decide(explore=True)
m.finish(t, 0.0, None, True)
saved = m.snapshot()
peer = TransitionReference("Q90", 0)
peer.restore(saved)
```

Seis IDs observables 0..5; dos acciones +/-1; exactamente dos decisiones por episodio. La referencia no conoce el mapping objetivo ni calcula recompensas; el llamador aporta sucesor/terminal/recompensa tras acción. Entrenamiento: explore=True, recompensa real 0 o .8, root0; prueba: explore=False y reward=None en ambas transiciones; no mezclar modos. Q-learning alpha=.25 gamma=.9, Q00 gamma0; MC90 retorno terminal y buffer del episodio; MODEL90 sucesor determinista observado y EMA de recompensa, planificación hasta dos pasos. Epsilon=.25, PCG64 por instancia, desempate +1 con margen 1e-10. Estado aprendido persiste entre episodios; snapshot JSON checksum y RNG solo límites de episodio, no autenticación ni rollback; no garantía de seguridad exhaustiva. No aplicar fuera de horizonte/estado/recompensa sin nuevo contrato. 
96B de valores aprendidos Q90/Q00/MC90 (192B arrays con visitas); MODEL90 108B aprendidos,204B arrays con visitas. RNG, Python, transitorios, serialización/RSS aparte. Snapshots finales en ensayo: Q90 631–635B, MC90 629–636B, MODEL90 624–632B. No equivalencia RAM de dispositivo. 
F16/16 Q90, MC90, MODEL90; Q00 F0/16. El banco es deliberadamente observable/Markov, determinista, horizonte corto. No evidencia de representación adquirida, crédito individual con distractores, G05, ni generalización. [Contrato](../protocols/R2.0.md) · [raw](../evidence/R2_1/result.json) · [resumen](../evidence/R2_1/summary.json). No repetir por inercia.
