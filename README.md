# Multi-Backtest

Multi-Backtest is a lightweight Python framework for running, comparing, and analyzing backtests of multiple trading strategies in a reproducible way. It is designed to simplify parallel testing of strategies across different instruments, manage historical data, compute key metrics, and produce comparative reports and visualizations.

Main features:

- Run and compare multiple backtests in an organized manner.
- Modular support for strategies, data sources, and metrics.
- Reproducible configuration via YAML/JSON files.
- Output of metrics, equity curves, and charts for analysis.
- Easy integration with pandas/numpy and simple optimization methods.

Requirements:

- Python 3.8+
- pandas, numpy, matplotlib (or other libraries listed in requirements.txt)

Quick install:

1. Create and activate a virtual environment:
   - Windows: python -m venv .venv && .venv\Scripts\activate
2. Install dependencies:
   - pip install -r requirements.txt

Basic usage:

- Prepare a configuration file (configs/example.yml).
- Run the main script (e.g., run_backtest.py) passing the configuration:
  - python run_backtest.py --config configs/example.yml
- Review results in the output folder (reports/ or output/ depending on configuration).

Suggested project structure:

- data/           -> historical data and fixtures
- strategies/     -> strategy implementations
- backtest/       -> backtesting engine
- configs/        -> run configurations
- reports/        -> results and charts
- tests/          -> unit tests

Contributing:

- Open issues for bugs or feature requests.
- Add tests for new functionality and submit a PR with a clear description.

License:

- Add a LICENSE file according to your preference (MIT, Apache-2.0, etc.).
