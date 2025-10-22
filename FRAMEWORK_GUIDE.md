# Guía del framework Multi-Backtest

A continuación se describe en detalle el propósito, diseño y comportamiento esperado del framework para que sirva como guía antes de comenzar la implementación.

## Objetivo general

- Un marco reproducible y modular para ejecutar backtests de estrategias de trading, comparar resultados y producir reportes.  
- Permitir mantener backtests personales dentro de una estructura común que facilite reutilizar código, probar variaciones y automatizar ejecuciones.

## Usuarios objetivo

- Tú (investigador/desarrollador) que quiere iterar rápido sobre ideas.
- Analistas que necesitan comparar muchas configuraciones.
- Futuras integraciones automáticas (optimización, CI, pipelines).

## Principios de diseño

- Modular: separar estrategia, motor, cargador de datos, runner y reportes.
- Reproducible: configuración por archivo (YAML/JSON) y resultados deterministas si se usan las mismas entradas.
- Minimal y extensible: empezar simple (MVP) y permitir plug-ins (slippage, execution models, métricas).
- Legible y testeable: APIs simples y tests unitarios.

## Componentes principales

- Strategy (interfaz): define `initialize`, `on_bar` / `on_tick` (por dato), y `finalize`. Contiene sólo la lógica de decisión (cuando comprar/vender).
- Backtest Engine: ejecuta el loop temporal, aplica órdenes, mantiene cash/posiciones/equity, registra trades y estados. Responsable de simular fills, comisiones y slippage.
- Data Loader / Normalizer: unifica formatos (timestamp, open/high/low/close/volume), resampling, manejo de husos horarios y gaps.
- Runner / Orchestrator: lee config, lanza 1..N backtests (serie o paralelo), guarda resultados y reportes.
- Metrics & Reporting: calcula métricas (CAGR, max drawdown, Sharpe, etc.), genera equity curves, tablas de resumen y gráficos.
- Persistence / Output: estructura de carpetas para outputs, logs, CSV/JSON de trades y pickles de resultados.
- Utils: indicadores, helpers de position sizing y money management, fixtures de datos para tests.

## Flujo de ejecución (alto nivel)

1. Runner lee archivo de configuración.
2. Data Loader carga y normaliza series de precios.
3. Se instancia la Strategy con parámetros.
4. Backtest Engine inicia: llama `strategy.initialize(bt)`.
5. Recorre barras/ticks: para cada unidad llama `strategy.on_bar(bar, bt)`, luego procesa órdenes y actualiza estado.
6. Al finalizar, engine llama `strategy.finalize(bt)` y calcula métricas.
7. Runner guarda reports, equity curves y logs.

## Decisiones de diseño importantes (y por qué)

- Bar vs Tick: empezar con barras (OHLCV) para MVP; ticks sólo si necesitas microstructure/market-making.
- Modelo de ejecución: `market-at-next-bar-close` es simple y reproducible. Luego añadir limit fills y slippage configurables.
- Position sizing separado: la estrategia decide señal, un módulo decide tamaño/orden (RiskManager).
- Comisiones/slippage paramétricos: permiten comparar condiciones realistas.

## Métricas mínimas (MVP)

- Total return, CAGR, max drawdown, drawdown duration, volatility, Sharpe ratio, número de trades, win rate, avg. P&L per trade, expectancy.

## Configuración y reproducibilidad

- Config YAML con: data path, símbolo, timeframe, cash inicial, strategy name + params, fees/slippage, output dir, seed (si hay aleatoriedad).
- Guardar copia del config usado junto a resultados.

## Extensibilidad (cómo crecerá)

- Plugins de execution model (market, limit), risk managers, optimizers (grid, random, bayes más adelante).
- Soporte paralelo con `multiprocessing` o `joblib` para ejecuciones múltiples.
- Integración con bases de datos (Parquet, SQL) y conectores a brokers en modo paper.

## Testing y validación

- Tests unitarios para: data loader, engine loop básico, cálculo de métricas, y una estrategia “toy” con comportamiento determinista.
- Tests de integración: ejecutar un pequeño dataset conocido y comparar equity esperada.

## MVP — lista de tareas prácticas (prioridad)

1. Estructura de carpetas:
   - backtest/
   - strategies/
   - data/
   - configs/
   - reports/
   - tests/
2. Clase `Strategy` (API mínima) y ejemplo de estrategia simple.
3. Backtest Engine con loop por barras, tracking de cash/pos/trades.
4. Data loader que normalice CSV a DataFrame con datetime index.
5. Runner CLI que lea config y ejecute un backtest.
6. Guardar equity curve + resumen métricas (CSV/JSON) y un plot PNG.
7. Tests básicos para engine y loader.

## Posibles riesgos / pitfalls

- Datos inconsistentes (timestamps duplicados, gaps): normalizar y testear.
- Ejecución no determinista si se usa orden aleatorio o paralelismo sin semilla.
- Sobreajuste: comparar many parameter sets sin validación out-of-sample.

## Recomendaciones para tus backtests actuales

- Portar una estrategia a la interfaz `Strategy`: separar lógica de señal de IO/plotting.
- Empezar con un dataset pequeño y reproducible; luego escalar.
- Mantener un archivo config por backtest y guardar outputs junto al config.

## Siguientes pasos sugeridos

- Confirmar el comportamiento de ejecución que quieres (ej. market on next bar close).
- Indicar qué estrategia quieres convertir primero (VWAP o EMA15+ORB5) para crear un ejemplo concreto y un test.
- Crear la estructura básica de archivos y la Strategy de ejemplo para el primer script elegido.

---
Guía creada para servir como referencia al comenzar la construcción del framework.
