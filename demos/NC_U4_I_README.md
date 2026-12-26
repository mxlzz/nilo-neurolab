# NeuroCore NC-U4-I · laboratorio local
Prototipo interno, no producto publicado ni integración Nilo.

1. Extraer todo el ZIP en una carpeta propia.
2. Se requiere Python 3 con NumPy ya disponible. Verificado Linux Python 3.12.16 / NumPy 2.3.5; Windows no verificado. El lanzador no instala nada.
3. Windows: ejecutar START_NEUROCORE.bat. Alternativa, desde la carpeta extraída:
   `python -m demos.ncu4i_local`
4. Abrir http://127.0.0.1:8765/ en el navegador. Si el puerto está ocupado: `python -m demos.ncu4i_local --port 8766`.
5. Elegir bits y orden de observaciones. Pedir acción. Elegir una consecuencia y refuerzo, o cerrar sin resultado. El núcleo ejecuta H y conserva su estado en consumer_state.json. No se altera el checkpoint original. Cambiar de carpeta o usar --state otro.json para una copia independiente.
6. Ctrl+C detiene el servidor. Si se detiene con una acción pendiente, al reiniciar se recupera la última transacción confirmada (no se aplica feedback pendiente).

Sólo un proceso por archivo de estado. No exponer el puerto fuera de loopback ni usar con entradas no confiables. El usuario dispone el resultado; no hay cuerpo/mundo ni objetivos simulados. El checkpoint H ya fue entrenado, no es un cerebro vacío. No prometer aprendizaje general, superioridad, adaptación prolongada ni paridad de cualquier entrada. El estado cambia realmente al entregar feedback. Las dos fuentes descartadas por la puerta aún pueden aportar al modelo auxiliar durante exploración.
 
Evidencia técnica: ocho transacciones comparadas con H directo, seis feedbacks artificiales y dos sin resultado, 68 solicitudes HTTP y 50 rechazos esperados; recuperación, guardas y paridad exactas. La UI se verificó con DOM modelado, no renderizado real. Ver `evidence/` y SHA256.json. Los snapshots de evidencia no deben usarse como estado de trabajo.
 
Código canónico: https://github.com/mxlzz/nilo-neurolab
