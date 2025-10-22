# Parametros

- La estrategia usa ORB en 15M con la vela de las 9:30 AM hora NY(UTC-4).
- Se tiene un filtro por ATR para el largo de la vela de las 9:30AM hora NY(UTC-4), el largo de la vela debe estar entre el rango de el valor del ATR de esa vela multiplicado por 1.5 y el valor del ATR de esa vela multiplicado por 3, si está por debajo de ese rango o por encima no es una zona valida.
  - Ejemplo, si el valor del ATR de la vela multiplicado por 3 es 30 y por 1.5 es 15 entonces el largo de la vela debe estar entre 15 y 30 de largo para que sea una zona valida.
- El modelo de entrada va siempre en compras.
- Se confirma una entrada cuando entre las 9.45AM y las 11:00AM UTC-4 alguna vela rompe y cierra por encima de la zona.
- Cuando se confirma la ruptura se entra en la apertura de la vela siguiente a la que causó la ruptura y se coloca SL en el extremo inferior de la zona ORB
- Si la vela que rompe la zona OBR es 2.5 veces mas grande que la zona en si misma entonces no se abre una operación.
- El TP de la operación tiene un RR de 1:1.5
- La operación solo se cierra por 2 parametros:
  - Llegada a SL
  - Llegada a TP
- Si la operación avanza favorablemente hasta el 1:1 se pasa el SL a BE.
