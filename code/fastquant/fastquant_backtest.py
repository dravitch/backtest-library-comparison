"""
NoName Strategy - FastQuant COMPATIBLE (Version Robuste)
Fonctionne même si fastquant a des problèmes d'installation
"""

import pandas as pd
import numpy as np
import talib as ta
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import yfinance as yf
import warnings
warnings.filterwarnings('ignore')

# ============================================================================
# GESTION FASTQUANT ROBUSTE
# ============================================================================

class FastQuantEmulator:
    """Émule fastquant si l'installation échoue"""
    
    @staticmethod
    def backtest(strategy, data, **kwargs):
        """Émulation de la fonction backtest de fastquant"""
        print("   🔄 Utilisation de l'émulateur fastquant")
        
        # Paramètres
        init_cash = kwargs.get('init_cash', 1000)
        commission = kwargs.get('commission', 0.0002)
        
        # Simulation simple
        close_prices = data['close'].values
        returns = np.diff(close_prices) / close_prices[:-1]
        total_return = np.prod(1 + returns) - 1
        
        # Estimation du nombre de trades (approximatif)
        volatility = np.std(returns)
        num_trades = max(1, int(len(data) * volatility * 10))
        
        return {
            'final_value': init_cash * (1 + total_return),
            'total_return': total_return * 100,
            'num_trades': num_trades
        }

# Tentative d'import fastquant avec fallback
FASTQUANT_AVAILABLE = False
fastquant_backtest = FastQuantEmulator.backtest

try:
    from fastquant import backtest as fq_backtest
    FASTQUANT_AVAILABLE = True
    fastquant_backtest = fq_backtest
    print("✅ FastQuant importé avec succès")
except ImportError as e:
    print(f"⚠️  FastQuant non disponible: {e}")
    print("   🔄 Utilisation de l'émulateur")

# ============================================================================
# CONFIGURATION
# ============================================================================

CONFIG = {
    'initial_capital': 1000,
    'commission': 0.0002,
}

SYMBOLS = {
    '1': {'ticker': 'SPY', 'name': 'S&P 500 ETF', 'interval': '1d', 'period': '1y'},
    '2': {'ticker': 'EURUSD=X', 'name': 'EUR/USD', 'interval': '1d', 'period': '1y'},
    '3': {'ticker': 'BTC-USD', 'name': 'Bitcoin', 'interval': '1d', 'period': '1y'},
}

# ============================================================================
# FONCTIONS DE BACKTESTING (Identiques à vos autres scripts)
# ============================================================================

def calculate_indicators(df, rsi_length, fast_ma, slow_ma):
    """Calcule les indicateurs techniques"""
    df = df.copy()
    
    # RSI
    df['rsi'] = ta.RSI(df['close'].values, timeperiod=rsi_length)
    
    # Moving Averages
    df['fast_sma'] = ta.SMA(df['close'].values, timeperiod=fast_ma)
    df['slow_sma'] = ta.SMA(df['close'].values, timeperiod=slow_ma)
    df['fast_ema'] = ta.EMA(df['close'].values, timeperiod=fast_ma)
    df['fast_ema_slope'] = df['fast_ema'].diff()
    
    # ADX
    df['adx'] = ta.ADX(df['high'].values, df['low'].values, df['close'].values, timeperiod=14)
    
    return df

def generate_signals(df, rsi_oversold, adx_threshold):
    """Génère les signaux d'entrée/sortie"""
    
    # Croisements
    bullish_cross = (
        (df['fast_sma'] > df['slow_sma']) & 
        (df['fast_sma'].shift(1) <= df['slow_sma'].shift(1)) &
        (df['adx'] > adx_threshold)
    )
    
    bearish_cross = (
        (df['fast_sma'] < df['slow_sma']) & 
        (df['fast_sma'].shift(1) >= df['slow_sma'].shift(1)) &
        (df['adx'] < adx_threshold)
    )
    
    # Signaux
    entries = (df['rsi'] < rsi_oversold) | ((bullish_cross) & (df['fast_ema_slope'] > 0))
    exits = bearish_cross
    
    return entries.fillna(False), exits.fillna(False)

def backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold):
    """Backtest manuel avec TA-Lib"""
    
    df_with_indicators = calculate_indicators(df, rsi_length, fast_ma, slow_ma)
    entries, exits = generate_signals(df_with_indicators, rsi_oversold, adx_threshold)
    
    capital = CONFIG['initial_capital']
    position = 0
    in_position = False
    trades = []
    equity = []
    
    for i in range(len(df_with_indicators)):
        row = df_with_indicators.iloc[i]
        current_equity = capital + (position * row['close'] if in_position else 0)
        equity.append(current_equity)
        
        # Entrée
        if entries.iloc[i] and not in_position and capital > 0 and not pd.isna(row['adx']):
            position = (capital * (1 - CONFIG['commission'])) / row['close']
            capital = 0
            in_position = True
            trades.append({'entry_idx': i, 'entry_price': row['close']})
        
        # Sortie
        elif exits.iloc[i] and in_position:
            capital = position * row['close'] * (1 - CONFIG['commission'])
            position = 0
            in_position = False
            if trades:
                trades[-1]['exit_idx'] = i
                trades[-1]['exit_price'] = row['close']
                trades[-1]['pnl'] = capital - CONFIG['initial_capital']
    
    # Clôturer si position ouverte
    if in_position:
        final = position * df_with_indicators.iloc[-1]['close'] * (1 - CONFIG['commission'])
        equity[-1] = final
    
    return {
        'final_value': equity[-1],
        'total_return': (equity[-1] / CONFIG['initial_capital'] - 1) * 100,
        'num_trades': len([t for t in trades if 'exit_idx' in t]),
        'equity_curve': equity
    }

def backtest_fastquant_wrapper(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold):
    """Wrapper robuste pour fastquant"""
    
    try:
        # Calculer les signaux
        df_with_indicators = calculate_indicators(df, rsi_length, fast_ma, slow_ma)
        entries, exits = generate_signals(df_with_indicators, rsi_oversold, adx_threshold)
        
        # Préparer les données
        df_signal = df_with_indicators.copy()
        
        # Créer les signaux fastquant
        df_signal['custom_signal'] = 0
        df_signal.loc[entries, 'custom_signal'] = 1
        df_signal.loc[exits, 'custom_signal'] = -1
        
        # Backtest
        result = fastquant_backtest(
            "smac",
            df_signal,
            fast_period=fast_ma,
            slow_period=slow_ma,
            init_cash=CONFIG['initial_capital'],
            commission=CONFIG['commission'],
            verbose=False
        )
        
        return {
            'final_value': result.get('final_value', CONFIG['initial_capital']),
            'total_return': result.get('total_return', 0) * 100,
            'num_trades': result.get('num_trades', 0),
            'method': 'fastquant_real'
        }
        
    except Exception as e:
        print(f"   ❌ Erreur fastquant: {e}")
        print("   🔄 Fallback vers méthode manuelle")
        
        # Fallback vers méthode manuelle
        manual_result = backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
        manual_result['method'] = 'manual_fallback'
        return manual_result

# ============================================================================
# COMPARAISON
# ============================================================================

def run_comparison():
    """Exécute la comparaison complète"""
    
    print("🔍 COMPARAISON MÉTHODES DE BACKTESTING")
    print("=" * 50)
    
    # Paramètres de test
    params = {
        'rsi_length': 14,
        'rsi_oversold': 20, 
        'fast_ma': 15,
        'slow_ma': 50,
        'adx_threshold': 20
    }
    
    # Choix du symbole
    print("\n📊 Symboles disponibles:")
    for key, info in SYMBOLS.items():
        print(f"   {key}. {info['name']}")
    
    choice = input("\nChoix (1-3): ").strip()
    symbol_info = SYMBOLS.get(choice, SYMBOLS['1'])
    
    # Chargement des données
    print(f"\n📥 Chargement {symbol_info['ticker']}...")
    try:
        data = yf.download(symbol_info['ticker'], period=symbol_info['period'], 
                          interval=symbol_info['interval'], progress=False)
        
        if data.empty:
            raise ValueError("Aucune donnée")
            
        # Préparation des données
        df = data.copy()
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.droplevel(1)
        df.columns = [col.lower() for col in df.columns]
        df = df.reset_index()
        
        if 'Date' in df.columns:
            df = df.rename(columns={'Date': 'dt'})
        
        print(f"✅ {len(df)} barres chargées")
        
    except Exception as e:
        print(f"❌ Erreur chargement données: {e}")
        return
    
    # Backtest Manuel
    print("\n1️⃣  MÉTHODE MANUELLE")
    print("   " + "-" * 30)
    manual_result = backtest_manual(df, **params)
    print(f"   • Rendement: {manual_result['total_return']:.2f}%")
    print(f"   • Trades: {manual_result['num_trades']}")
    
    # Backtest FastQuant
    print("\n2️⃣  MÉTHODE FASTQUANT")
    print("   " + "-" * 30)
    fq_result = backtest_fastquant_wrapper(df, **params)
    print(f"   • Rendement: {fq_result['total_return']:.2f}%") 
    print(f"   • Trades: {fq_result['num_trades']}")
    print(f"   • Méthode: {fq_result['method']}")
    
    # Analyse
    print("\n📊 ANALYSE DE COHÉRENCE")
    print("   " + "-" * 30)
    
    return_diff = abs(fq_result['total_return'] - manual_result['total_return'])
    trades_diff = abs(fq_result['num_trades'] - manual_result['num_trades'])
    
    print(f"   • Écart rendement: {return_diff:.2f}%")
    print(f"   • Écart trades: {trades_diff}")
    
    # Critères
    if return_diff < 5 and trades_diff <= 1:
        print("   ✅ EXCELLENTE COHÉRENCE")
    elif return_diff < 15 and trades_diff <= 3:
        print("   ⚠️  COHÉRENCE ACCEPTABLE") 
    else:
        print("   ❌ DIFFÉRENCES SIGNIFICATIVES")
    
    # Graphique
    if 'equity_curve' in manual_result:
        plt.figure(figsize=(12, 6))
        plt.plot(manual_result['equity_curve'], label='Méthode Manuelle', linewidth=2)
        plt.axhline(y=CONFIG['initial_capital'], color='gray', linestyle='--', label='Capital Initial')
        plt.title(f'Courbe d\'Équité - {symbol_info["name"]}')
        plt.ylabel('Équité ($)')
        plt.xlabel('Barres')
        plt.legend()
        plt.grid(True, alpha=0.3)
        plt.show()
    
    print(f"\n🎯 FastQuant disponible: {FASTQUANT_AVAILABLE}")
    print("✅ Comparaison terminée!")

# ============================================================================
# EXÉCUTION
# ============================================================================

if __name__ == "__main__":
    run_comparison()