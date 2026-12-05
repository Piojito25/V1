# Agente de finanzas y vida: plan

## 1. Objetivo
Un agente que, sin que el usuario cargue nada a mano, registra sus gastos de Mercado Pago, le muestra un dashboard
con en qué gasta y cuánto va a necesitar el mes siguiente, y le avisa de vencimientos, fechas importantes y pendientes.

## 2. Usuario
Una persona en Argentina que usa iPhone. Gasta en pesos argentinos (ARS), casi todo desde Mercado Pago.
Convive con Rocío Bella, que cobra con un Point en la misma cuenta de MP.

## 3. Flujo paso a paso
1. **Todos los días a las 9:00 (hora de Argentina)** se activa una tarea programada del agente.
2. El agente lee los movimientos nuevos de Mercado Pago (API `v1/payments/search`, como pagador y como cobrador).
3. Clasifica cada movimiento según las reglas de la sección 6.
4. Busca la cotización del **dólar tarjeta** y convierte los gastos en USD.
5. Actualiza el dashboard.
6. Manda **una notificación** a la app de Claude en el iPhone con el resumen del día:
   gastos de ayer, vencimientos próximos, pendientes y las preguntas abiertas
   (por ejemplo, "¿Para qué fue la transferencia a Rocío?").
7. El usuario responde en la misma conversación ("alquiler", "ya pagué", "agregá: cumple de mamá 12/3").

## 4. Inputs
| Dato | Origen |
|---|---|
| Gastos e ingresos de MP | API de Mercado Pago, automático |
| Sueldo + horas extra | El usuario, una vez por mes (el agente se lo pregunta) |
| Total del resumen de la tarjeta | El usuario, cuando cierra (el 23) |
| Destino de las transferencias a Rocío o a cuentas propias | El usuario responde: Alquiler / Luz / Gas / Gasto de la casa / No contar |
| Alquiler pagado | El usuario confirma "sí" (monto cargado: $645.000, editable) |
| Fechas importantes y pendientes | El usuario se las dice al agente |
| Dólar tarjeta | Automático, desde internet |

## 5. Outputs
- **Dashboard** (web, usable desde el iPhone):
  - Gastos del mes por categoría
  - Ingresos del mes contra gastos: cuánto sobra o falta
  - **Estimado del mes siguiente** = gastos fijos + promedio de los gastos variables (últimos 3 meses),
    comparado con el ingreso promedio
  - Lista de gastos fijos (editable) y cuáles faltan este mes
  - Lista de movimientos
- **Notificación diaria** a las 9:00 en la app de Claude.

## 6. Reglas principales
- Moneda principal: ARS. Lo que esté en USD se convierte **siempre al dólar tarjeta**.
- **No es ingreso ni gasto:**
  - "Pago Debin" / "Bank Transfer" (plata que el usuario pasa de su banco a MP)
  - Cobros del Point ("Venta presencial"), que son del trabajo de Rocío
- **Gasto del usuario:** todo lo demás que sale de MP (compras, Mercado Libre, cuotas de Mercado Crédito, servicios).
- **Transferencias a Rocío o a una cuenta propia:** no se cuentan solas; el agente pregunta para qué fue.
- **Ingresos:** solo los que carga el usuario (sueldo + horas extra), con un recordatorio mensual.
- **Tarjeta de crédito:** se paga desde el banco, así que no aparece en MP. El usuario carga el total del resumen.
  Claude y Apple TV (en USD) van dentro de ese total y se muestran por separado, para no contarlos dos veces.

## 7. Vencimientos y fechas
| Qué | Cuándo | Aviso |
|---|---|---|
| Alquiler | Antes del 10 de cada mes | El día 7: "¿Ya pagaste el alquiler?" |
| Tarjeta | Cierra el 23, vence el 4 | El 23: "¿Cuánto vino el resumen?". El 2: "Vence la tarjeta" |
| Cuota de Mercado Crédito | Día 3 | El día 1 |
| Luz / Gas | Las paga Rocío; el usuario le transfiere | Se aprende la fecha de las transferencias |
| Ingresos | Cada mes | "¿Cuánto cobraste este mes?" |
| Cumpleaños, turnos, pendientes | Los que cargue el usuario | El día antes y el mismo día |

## 8. Categorías iniciales
Supermercado, Comida y salidas, Transporte, Hogar, Compras Mercado Libre, Suscripciones, Servicios (luz/gas),
Tarjeta, Cuotas, Alquiler, Otros. Se pueden editar.

## 9. Criterios de calidad
- Ningún movimiento se cuenta dos veces (Debin, Point, transferencias propias, tarjeta).
- El resumen diario es corto: se lee en 10 segundos.
- El estimado del mes siguiente explica de dónde sale (fijos + promedio de variables).
- El agente pregunta solo cuando no puede saberlo: transferencias a Rocío, ingresos, total de la tarjeta.
- El agente nunca mueve plata: la API se usa solo para leer.

## 10. Riesgos y pendientes
- **Dólar tarjeta:** hay que habilitar en el entorno el sitio de donde se toma la cotización (por ejemplo, dolarapi.com).
- La clave de Mercado Pago da acceso completo a la cuenta: queda guardada como secreto del entorno `V1`,
  nunca en el código ni en el dashboard.
- Gastos en efectivo que no pasan por MP: el usuario puede cargarlos a mano si quiere.
- Las fechas de la luz y el gas se van a aprender de las transferencias a Rocío.

## 11. Arquitectura propuesta (versión 1)
- **Dashboard:** artifact web de Claude con base de datos propia. Se abre desde el iPhone y se agrega a la pantalla de inicio.
- **Agente:** tarea programada diaria (9:00, America/Argentina/Buenos_Aires) en el entorno `V1`, que ya tiene acceso
  a `api.mercadopago.com` con la clave guardada. Lee MP, clasifica, escribe en la base del dashboard y manda la notificación.
- **Conversación:** el usuario responde en la sesión del agente; las respuestas actualizan la base de datos.
