"""
NoName Trading Strategy - Comparaison TA-Lib Manuel vs VectorBT
Version 2.1 - Bug TypeError corrigé
"""

import pandas as pd
import numpy as np
import talib as ta
import vectorbt as vbt
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import yfinance as yf
import json
import hashlib
import os
import warnings

# Supprimer les warnings de dépréciation
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", message=".*'H' is deprecated.*")

# ============================================================================
# CONFIGURATION
# ============================================================================

CONFIG = {
    "initial_capital": 1000,
    "commission": 0.0002,  # 0.02%
    "cache_file": "optimization_cache_vbt.json",
}

SYMBOLS = {
    "1": {"ticker": "SPY", "name": "S&P 500 ETF", "interval": "1d", "years": 5},
    "2": {"ticker": "EURUSD=X", "name": "EUR/USD", "interval": "1d", "years": 5},
    "3": {"ticker": "BTC-USD", "name": "Bitcoin", "interval": "1d", "years": 5},
    "4": {"ticker": "SPY", "name": "S&P 500 ETF (1h)", "interval": "1h", "years": 1.9},
    "5": {"ticker": "BTC-USD", "name": "Bitcoin (1h)", "interval": "1h", "years": 1.9},
}

# ============================================================================
# UTILITAIRES CACHE
# ============================================================================


def load_cache():
    """Charge le cache des optimisations"""
    if os.path.exists(CONFIG["cache_file"]):
        try:
            with open(CONFIG["cache_file"], "r") as f:
                return json.load(f)
        except:
            return {}
    return {}


def save_cache(cache):
    """Sauvegarde le cache"""
    with open(CONFIG["cache_file"], "w") as f:
        json.dump(cache, f, indent=2)


def get_cache_key(symbol, start, end, params):
    """Génère une clé unique pour le cache"""
    key = f"{symbol}_{start}_{end}_{str(params)}"
    return hashlib.md5(key.encode()).hexdigest()


# ============================================================================
# CHARGEMENT DONNÉES
# ============================================================================


def fetch_data(symbol, start_date, end_date, interval="1d"):
    """Charge les données Yahoo Finance"""

    # Ajustement pour intervalle 1h (limite 730 jours)
    if interval == "1h":
        end_dt = (
            datetime.strptime(end_date, "%Y-%m-%d")
            if isinstance(end_date, str)
            else end_date
        )
        start_dt = (
            datetime.strptime(start_date, "%Y-%m-%d")
            if isinstance(start_date, str)
            else start_date
        )

        if (end_dt - start_dt).days > 720:
            start_dt = end_dt - timedelta(days=720)
            start_date = start_dt.strftime("%Y-%m-%d")
            print(f"   ⚠️  Limite yfinance : ajusté à {start_date}")

    print(f"📥 Téléchargement {symbol} ({start_date} → {end_date})...")

    data = yf.download(
        symbol, start=start_date, end=end_date, interval=interval, progress=False
    )

    if data.empty:
        raise ValueError(f"Aucune donnée disponible pour {symbol}")

    # Standardiser
    df = data.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)
    df.columns = [col.lower() for col in df.columns]

    print(f"✓ {len(df)} barres chargées")

    return df


# ============================================================================
# CALCUL INDICATEURS (Vectorisé) - SÉPARATION PROPRE
# ============================================================================


def calculate_indicators(df, rsi_length, fast_ma, slow_ma):
    """
    Calcule UNIQUEMENT les indicateurs techniques (pas les signaux).

    Paramètres acceptés : rsi_length, fast_ma, slow_ma
    """

    df = df.copy()

    # RSI
    df["rsi"] = ta.RSI(df["close"].values, timeperiod=rsi_length)

    # Moving Averages
    df["fast_sma"] = ta.SMA(df["close"].values, timeperiod=fast_ma)
    df["slow_sma"] = ta.SMA(df["close"].values, timeperiod=slow_ma)
    df["fast_ema"] = ta.EMA(df["close"].values, timeperiod=fast_ma)
    df["fast_ema_slope"] = df["fast_ema"].diff()

    # ADX
    df["adx"] = ta.ADX(
        df["high"].values, df["low"].values, df["close"].values, timeperiod=14
    )

    return df


def generate_signals(df, rsi_oversold, adx_threshold):
    """
    Génère les signaux d'entrée/sortie à partir d'un DataFrame avec indicateurs calculés.

    Paramètres acceptés : rsi_oversold, adx_threshold
    Pré-requis : df doit contenir les colonnes calculées par calculate_indicators()
    """

    # Vérifier que les indicateurs sont présents
    required_cols = ["rsi", "fast_sma", "slow_sma", "fast_ema_slope", "adx"]
    missing = [col for col in required_cols if col not in df.columns]
    if missing:
        raise ValueError(
            f"Indicateurs manquants : {missing}. Exécuter calculate_indicators() d'abord."
        )

    # Croisements
    bullish_cross = (
        (df["fast_sma"] > df["slow_sma"])
        & (df["fast_sma"].shift(1) <= df["slow_sma"].shift(1))
        & (df["adx"] > adx_threshold)
    )

    bearish_cross = (
        (df["fast_sma"] < df["slow_sma"])
        & (df["fast_sma"].shift(1) >= df["slow_sma"].shift(1))
        & (df["adx"] < adx_threshold)
    )

    # Signaux
    entries = (df["rsi"] < rsi_oversold) | (
        (bullish_cross) & (df["fast_ema_slope"] > 0)
    )
    exits = bearish_cross

    return entries.fillna(False), exits.fillna(False)


# ============================================================================
# BACKTESTING MANUEL (TA-Lib)
# ============================================================================


def backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold):
    """Backtest manuel avec TA-Lib - Appelle les fonctions séparément"""

    # Étape 1 : Calculer les indicateurs (3 paramètres)
    df_with_indicators = calculate_indicators(df, rsi_length, fast_ma, slow_ma)

    # Étape 2 : Générer les signaux (2 paramètres)
    entries, exits = generate_signals(df_with_indicators, rsi_oversold, adx_threshold)

    # Étape 3 : Exécuter le backtest
    capital = CONFIG["initial_capital"]
    position = 0
    in_position = False
    trades = []
    equity = []

    for i in range(len(df_with_indicators)):
        row = df_with_indicators.iloc[i]
        current_equity = capital + (position * row["close"] if in_position else 0)
        equity.append(current_equity)

        # Entrée
        if (
            entries.iloc[i]
            and not in_position
            and capital > 0
            and not pd.isna(row["adx"])
        ):
            position = (capital * (1 - CONFIG["commission"])) / row["close"]
            capital = 0
            in_position = True
            trades.append({"entry_idx": i, "entry_price": row["close"]})

        # Sortie
        elif exits.iloc[i] and in_position:
            capital = position * row["close"] * (1 - CONFIG["commission"])
            position = 0
            in_position = False
            if trades:
                trades[-1]["exit_idx"] = i
                trades[-1]["exit_price"] = row["close"]
                trades[-1]["pnl"] = capital - CONFIG["initial_capital"]

    # Clôturer si position ouverte
    if in_position:
        final = (
            position * df_with_indicators.iloc[-1]["close"] * (1 - CONFIG["commission"])
        )
        equity[-1] = final

    return {
        "equity": pd.Series(equity, index=df.index),
        "trades": trades,
        "final_value": equity[-1],
    }


# ============================================================================
# BACKTESTING VECTORBT
# ============================================================================


def backtest_vectorbt(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold):
    """Backtest avec VectorBT - Appelle les fonctions séparément"""

    # Étape 1 : Calculer les indicateurs (3 paramètres)
    df_with_indicators = calculate_indicators(df, rsi_length, fast_ma, slow_ma)

    # Étape 2 : Générer les signaux (2 paramètres)
    entries, exits = generate_signals(df_with_indicators, rsi_oversold, adx_threshold)

    # Déterminer la fréquence
    if len(df) > 5000:
        freq = "h"
    else:
        freq = "D"

    # Nettoyer les signaux conflictuels (entry et exit le même jour)
    entries_clean = entries.copy()
    exits_clean = exits.copy()

    # Si entry et exit le même jour, priorité au exit
    conflict = entries & exits
    entries_clean[conflict] = False

    # VectorBT Portfolio avec paramètres stricts
    portfolio = vbt.Portfolio.from_signals(
        close=df["close"],
        entries=entries_clean,
        exits=exits_clean,
        init_cash=CONFIG["initial_capital"],
        fees=CONFIG["commission"],
        freq=freq,
        upon_opposite_entry="Ignore",
        upon_long_conflict="Ignore",
        accumulate=False,
        allow_partial=True,
    )

    return {
        "portfolio": portfolio,
        "equity": portfolio.value(),
        "trades": portfolio.trades.records,
        "final_value": portfolio.final_value(),
    }


# ============================================================================
# OPTIMISATION
# ============================================================================


def optimize_strategy(df, symbol, param_ranges=None, use_cache=True):
    """Optimise les paramètres avec VectorBT (ultra-rapide)"""

    if param_ranges is None:
        # Adapter selon le timeframe
        if len(df) > 10000:
            param_ranges = {
                "rsi_length": [5, 7, 10, 14],
                "rsi_oversold": [20, 25, 30, 35],
                "fast_ma": [5, 10, 15, 20, 30],
                "slow_ma": [25, 50, 75, 100, 150],
                "adx_threshold": [10, 15, 20, 25],
            }
        else:
            param_ranges = {
                "rsi_length": [7, 14, 21],
                "rsi_oversold": [15, 20, 25, 30],
                "fast_ma": [10, 15, 23, 30, 50],
                "slow_ma": [50, 100, 123, 150, 200],
                "adx_threshold": [15, 20, 25, 30],
            }

    # Vérifier cache
    if use_cache:
        cache = load_cache()
        cache_key = get_cache_key(
            symbol, str(df.index[0]), str(df.index[-1]), param_ranges
        )

        if cache_key in cache:
            print("📦 Cache trouvé - Chargement des paramètres optimaux")
            return cache[cache_key]

    print("\n🔍 Optimisation avec VectorBT (vectorisé)...")
    total_combinations = np.prod([len(v) for v in param_ranges.values()])
    print(f"   Espace: {total_combinations} combinaisons")

    results = []
    tested = 0

    for rsi_len in param_ranges["rsi_length"]:
        for rsi_os in param_ranges["rsi_oversold"]:
            for fast in param_ranges["fast_ma"]:
                for slow in param_ranges["slow_ma"]:
                    if fast >= slow:
                        continue

                    for adx in param_ranges["adx_threshold"]:
                        tested += 1

                        # Afficher progression tous les 10%
                        if tested % max(1, total_combinations // 10) == 0:
                            pct = tested / total_combinations * 100
                            print(
                                f"   Progress: {tested}/{total_combinations} ({pct:.0f}%)"
                            )

                        try:
                            result = backtest_vectorbt(
                                df, rsi_len, rsi_os, fast, slow, adx
                            )

                            sharpe = result["portfolio"].sharpe_ratio()
                            total_return = result["portfolio"].total_return() * 100
                            num_trades = result["portfolio"].trades.count()

                            if num_trades > 0:
                                results.append(
                                    {
                                        "rsi_length": rsi_len,
                                        "rsi_oversold": rsi_os,
                                        "fast_ma": fast,
                                        "slow_ma": slow,
                                        "adx_threshold": adx,
                                        "sharpe": sharpe,
                                        "return": total_return,
                                        "trades": num_trades,
                                    }
                                )
                        except Exception as e:
                            pass

    if not results:
        print("❌ Aucun résultat valide")
        return None

    # Meilleur Sharpe
    results_df = pd.DataFrame(results)
    best = results_df.loc[results_df["sharpe"].idxmax()]

    print(f"\n🏆 Meilleur Sharpe: {best['sharpe']:.3f}")
    print(f"   Rendement: {best['return']:.2f}%")
    print(f"   Trades: {int(best['trades'])}")
    print(f"\n   Paramètres:")
    print(f"   • rsi_length: {int(best['rsi_length'])}")
    print(f"   • rsi_oversold: {int(best['rsi_oversold'])}")
    print(f"   • fast_ma: {int(best['fast_ma'])}")
    print(f"   • slow_ma: {int(best['slow_ma'])}")
    print(f"   • adx_threshold: {int(best['adx_threshold'])}")

    # Sauvegarder cache
    if use_cache:
        cache[cache_key] = {
            "params": {
                "rsi_length": int(best["rsi_length"]),
                "rsi_oversold": int(best["rsi_oversold"]),
                "fast_ma": int(best["fast_ma"]),
                "slow_ma": int(best["slow_ma"]),
                "adx_threshold": int(best["adx_threshold"]),
            },
            "sharpe": float(best["sharpe"]),
            "return": float(best["return"]),
            "trades": int(best["trades"]),
        }
        save_cache(cache)

    return cache[cache_key]


# ============================================================================
# COMPARAISON
# ============================================================================


def compare_methods(df, params):
    """Compare TA-Lib Manuel vs VectorBT"""

    print("\n" + "=" * 70)
    print("COMPARAISON DES MÉTHODES")
    print("=" * 70)

    # Extraire les paramètres
    rsi_length = params["rsi_length"]
    rsi_oversold = params["rsi_oversold"]
    fast_ma = params["fast_ma"]
    slow_ma = params["slow_ma"]
    adx_threshold = params["adx_threshold"]

    # Méthode 1: Manuel
    print("\n1️⃣  TA-Lib Manuel...")
    manual = backtest_manual(
        df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold
    )

    manual_return = (manual["final_value"] / CONFIG["initial_capital"] - 1) * 100
    manual_trades = len([t for t in manual["trades"] if "exit_idx" in t])

    equity_series = manual["equity"].pct_change().dropna()
    manual_sharpe = (
        np.sqrt(252) * equity_series.mean() / equity_series.std()
        if equity_series.std() > 0
        else 0
    )

    print(f"   ✓ Rendement: {manual_return:.2f}%")
    print(f"   ✓ Trades: {manual_trades}")
    print(f"   ✓ Sharpe: {manual_sharpe:.3f}")

    # Méthode 2: VectorBT
    print("\n2️⃣  VectorBT...")
    vbt_result = backtest_vectorbt(
        df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold
    )

    vbt_return = vbt_result["portfolio"].total_return() * 100
    vbt_trades = vbt_result["portfolio"].trades.count()
    vbt_sharpe = vbt_result["portfolio"].sharpe_ratio()

    print(f"   ✓ Rendement: {vbt_return:.2f}%")
    print(f"   ✓ Trades: {vbt_trades}")
    print(f"   ✓ Sharpe: {vbt_sharpe:.3f}")

    # Diagnostic des signaux
    df_test = calculate_indicators(df, rsi_length, fast_ma, slow_ma)
    entries, exits = generate_signals(df_test, rsi_oversold, adx_threshold)

    print(f"\n🔍 Diagnostic des signaux:")
    print(f"   • Total signaux d'entrée: {entries.sum()}")
    print(f"   • Total signaux de sortie: {exits.sum()}")
    print(
        f"   • Signaux conflictuels (entry & exit même jour): {(entries & exits).sum()}"
    )

    # Comparaison
    print("\n" + "=" * 70)
    print("ANALYSE")
    print("=" * 70)

    return_diff = abs(vbt_return - manual_return)
    trades_diff = abs(vbt_trades - manual_trades)
    sharpe_diff = abs(vbt_sharpe - manual_sharpe)

    print(f"\n📊 Écart rendement: {return_diff:.2f}%")
    print(f"📊 Écart trades: {trades_diff}")
    print(f"📊 Écart Sharpe: {sharpe_diff:.3f}")

    # Critères adaptatifs
    max_return_diff = 40 if manual_trades < 5 else 20 if manual_trades < 10 else 10
    max_trades_diff = 2 if manual_trades < 5 else 3

    is_coherent = return_diff < max_return_diff and trades_diff <= max_trades_diff

    if is_coherent:
        print(f"\n✅ COHÉRENT (écart rendement < {max_return_diff}%)")
        if manual_trades < 5:
            print(f"   ⚠️  Seulement {manual_trades} trades - validation limitée")
    else:
        print(f"\n❌ INCOHÉRENT")
        print(f"   Écart rendement: {return_diff:.1f}% (max: {max_return_diff}%)")
        print(f"   Écart trades: {trades_diff} (max: {max_trades_diff})")

        if return_diff > 100:
            print(f"\n   💡 Écart MAJEUR détecté - Causes possibles:")
            print(f"      • VectorBT pourrait gérer les exits différemment")
            print(f"      • Position non fermée à la fin du backtest")
            print(f"      • Signaux conflictuels (entry/exit même jour)")
            print(f"      • Gestion des NaN différente dans les indicateurs")

    return {
        "manual": {
            "return": manual_return,
            "trades": manual_trades,
            "sharpe": manual_sharpe,
        },
        "vectorbt": {"return": vbt_return, "trades": vbt_trades, "sharpe": vbt_sharpe},
        "coherent": is_coherent,
    }


# ============================================================================
# VISUALISATION
# ============================================================================


def plot_comparison(df, params, symbol_name):
    """Graphiques de comparaison"""

    # Extraire les paramètres
    rsi_length = params["rsi_length"]
    rsi_oversold = params["rsi_oversold"]
    fast_ma = params["fast_ma"]
    slow_ma = params["slow_ma"]
    adx_threshold = params["adx_threshold"]

    manual = backtest_manual(
        df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold
    )
    vbt_result = backtest_vectorbt(
        df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold
    )

    fig, axes = plt.subplots(2, 2, figsize=(16, 10))
    fig.suptitle(f"NoName Strategy - {symbol_name}", fontsize=16, fontweight="bold")

    # Équité Manuel
    ax1 = axes[0, 0]
    manual["equity"].plot(ax=ax1, color="#3498db", linewidth=2)
    ax1.set_title("Équité - TA-Lib Manuel", fontweight="bold")
    ax1.set_ylabel("Équité ($)")
    ax1.grid(alpha=0.3)

    # Équité VectorBT
    ax2 = axes[0, 1]
    vbt_result["equity"].plot(ax=ax2, color="#e74c3c", linewidth=2)
    ax2.set_title("Équité - VectorBT", fontweight="bold")
    ax2.set_ylabel("Équité ($)")
    ax2.grid(alpha=0.3)

    # Comparaison rendements
    ax3 = axes[1, 0]
    methods = ["Manuel", "VectorBT"]
    returns = [
        (manual["final_value"] / CONFIG["initial_capital"] - 1) * 100,
        vbt_result["portfolio"].total_return() * 100,
    ]
    colors = ["#3498db", "#e74c3c"]
    bars = ax3.bar(methods, returns, color=colors, alpha=0.7, edgecolor="black")
    ax3.set_title("Rendement Total", fontweight="bold")
    ax3.set_ylabel("Rendement (%)")
    ax3.axhline(0, color="black", linewidth=0.5)
    ax3.grid(alpha=0.3, axis="y")

    for bar in bars:
        height = bar.get_height()
        ax3.text(
            bar.get_x() + bar.get_width() / 2.0,
            height,
            f"{height:.1f}%",
            ha="center",
            va="bottom" if height > 0 else "top",
            fontweight="bold",
        )

    # Comparaison trades
    ax4 = axes[1, 1]
    trades = [
        len([t for t in manual["trades"] if "exit_idx" in t]),
        vbt_result["portfolio"].trades.count(),
    ]
    bars = ax4.bar(methods, trades, color=colors, alpha=0.7, edgecolor="black")
    ax4.set_title("Nombre de Trades", fontweight="bold")
    ax4.set_ylabel("Trades")
    ax4.grid(alpha=0.3, axis="y")

    for bar in bars:
        height = bar.get_height()
        ax4.text(
            bar.get_x() + bar.get_width() / 2.0,
            height,
            f"{int(height)}",
            ha="center",
            va="bottom",
            fontweight="bold",
        )

    plt.tight_layout()
    return fig


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 70)
    print("NONAME STRATEGY - TA-LIB vs VECTORBT")
    print("=" * 70)

    # Menu actifs
    print("\nActifs disponibles:")
    for key, info in SYMBOLS.items():
        print(f"  {key}. {info['name']}")

    choice = input("\nVotre choix (1-5): ").strip()

    if choice not in SYMBOLS:
        choice = "1"

    symbol_info = SYMBOLS[choice]

    # Charger données
    end_date = datetime.now()
    start_date = end_date - timedelta(days=int(symbol_info["years"] * 365))

    df = fetch_data(
        symbol_info["ticker"],
        start_date.strftime("%Y-%m-%d"),
        end_date.strftime("%Y-%m-%d"),
        symbol_info["interval"],
    )

    # Optimiser
    optimization = optimize_strategy(df, symbol_info["ticker"])

    if optimization:
        # Comparer
        params = optimization["params"]
        comparison = compare_methods(df, params)

        # Mode debug si incohérent
        if not comparison["coherent"]:
            print("\n" + "=" * 70)
            print("🔬 MODE DEBUG - Analyse des Trades")
            print("=" * 70)

            # Extraire les paramètres
            rsi_length = params["rsi_length"]
            rsi_oversold = params["rsi_oversold"]
            fast_ma = params["fast_ma"]
            slow_ma = params["slow_ma"]
            adx_threshold = params["adx_threshold"]

            # Backtest manuel détaillé
            manual = backtest_manual(
                df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold
            )
            print(f"\n📊 Trades Manuel (premiers 5):")
            for i, trade in enumerate(manual["trades"][:5]):
                if "exit_idx" in trade:
                    entry_date = df.index[trade["entry_idx"]]
                    exit_date = df.index[trade["exit_idx"]]
                    pnl_pct = (trade["exit_price"] / trade["entry_price"] - 1) * 100
                    print(f"   Trade #{i+1}: {entry_date.date()} → {exit_date.date()}")
                    print(
                        f"      Prix: ${trade['entry_price']:.2f} → ${trade['exit_price']:.2f} ({pnl_pct:+.1f}%)"
                    )

            # VectorBT détaillé
            vbt_result = backtest_vectorbt(
                df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold
            )
            if vbt_result["portfolio"].trades.count() > 0:
                print(f"\n📊 Trades VectorBT (premiers 5):")
                trades_df = vbt_result["portfolio"].trades.records_readable
                for i, row in trades_df.head(5).iterrows():
                    print(
                        f"   Trade #{i+1}: {row['Entry Timestamp']} → {row['Exit Timestamp']}"
                    )
                    print(
                        f"      Prix: ${row['Entry Price']:.2f} → ${row['Exit Price']:.2f} ({row['Return']:.1%})"
                    )

        # Visualiser
        fig = plot_comparison(df, params, symbol_info["name"])
        filename = f"noname_vbt_{symbol_info['ticker'].replace('=', '_').replace('-', '_')}.png"
        plt.savefig(filename, dpi=300, bbox_inches="tight")
        print(f"\n✓ Graphiques: {filename}")
        plt.show()

    print("\n✅ Terminé !")
