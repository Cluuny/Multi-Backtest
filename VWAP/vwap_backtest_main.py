import pandas as pd
import numpy as np
import yfinance as yf
import pandas_ta as ta
from backtesting import Backtest, Strategy

# Parámetros configurables
LEN = 25
STD1 = 1.0
STD2 = 2.25
MIN_Z, MAX_Z = -3.8, -0.6
TRIGGER_BARS = 5
SAFETY_BARS = 10


class VWAPBandsStrategy(Strategy):
    def init(self):
        df = self.data.df

        # Fuente de precio
        typ = (df["High"] + df["Low"] + df["Close"]) / 3

        # VWAP y SD rolling
        df["VWAP_num"] = typ * df["Volume"]
        df["VWAP_den"] = df["Volume"]
        df["VWAP"] = (
            df["VWAP_num"].rolling(LEN).sum() / df["VWAP_den"].rolling(LEN).sum()
        )

        df["P2W"] = typ**2 * df["Volume"]
        var = (df["P2W"].rolling(LEN).sum() / df["Volume"].rolling(LEN).sum()) - df[
            "VWAP"
        ] ** 2
        df["SD"] = np.sqrt(np.maximum(var, 0))

        # Bandas
        df["up1"] = df["VWAP"] + STD1 * df["SD"]
        df["dn1"] = df["VWAP"] - STD1 * df["SD"]
        df["up2"] = df["VWAP"] + STD2 * df["SD"]
        df["dn2"] = df["VWAP"] - STD2 * df["SD"]
        df["z"] = (df["Close"] - df["VWAP"]) / df["SD"]

        # Indicadores adicionales
        df["RSI14"] = ta.rsi(df["Close"], length=14)

        # Inyectar a la estrategia
        self.vwap = self.I(lambda: df["VWAP"])
        self.dn1 = self.I(lambda: df["dn1"])
        self.up2 = self.I(lambda: df["up2"])
        self.z = self.I(lambda: df["z"])
        self.rsi = self.I(lambda: df["RSI14"])

        self.signal_bar = None
        self.entry_bar = None

    def next(self):
        i = len(self.data.Close) - 1
        close = self.data.Close[-1]
        high = self.data.High[-1]

        # Condición de entrada base
        if self.signal_bar is None:
            if (
                close < self.dn1[-1]
                and MIN_Z <= self.z[-1] <= MAX_Z
                and self.rsi[-1] > 30
            ):
                self.signal_bar = i

        # Trigger
        if self.signal_bar is not None and i <= self.signal_bar + TRIGGER_BARS:
            past_high = self.data.High[self.signal_bar]
            if high > past_high:
                self.buy()
                self.entry_bar = i
                self.signal_bar = None

        # Salida lógica
        if self.position.is_long:
            if close > self.up2[-1]:
                self.position.close()
            elif self.entry_bar is not None and i - self.entry_bar >= SAFETY_BARS:
                self.position.close()


# ========== Descarga de datos ==========
ticker = "GC=F"  # Futuros de oro

df = yf.download(ticker, period="7d", interval="5m")

# Corregir MultiIndex si existe
if isinstance(df.columns, pd.MultiIndex):
    df.columns = df.columns.get_level_values(0)

# Verificación de columnas necesarias
df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()

# ========== Backtest ==========
bt = Backtest(df, VWAPBandsStrategy, cash=5000, commission=0.0002)
stats = bt.run()
print(stats)
bt.plot()
