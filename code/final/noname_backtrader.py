"""
NoName Trading Strategy - Comparaison TA-Lib Manuel vs Backtrader
Version 1.1 - Bug "Aucun résultat valide" corrigé
"""

import pandas as pd
import numpy as np
import talib as ta
import backtrader as bt
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import yfinance as yf
import json
import hashlib
import os
import warnings

# Supprimer les warnings
warnings.filterwarnings('ignore', category=FutureWarning)
warnings.filterwarnings('ignore', message=".*'H' is deprecated.*")

# ============================================================================
# CONFIGURATION
# ============================================================================

CONFIG = {
    'initial_capital': 1000,
    'commission': 0.0002,  # 0.02%
    'cache_file': 'optimization_cache_bt.json'
}

SYMBOLS = {
    '1': {'ticker': 'SPY', 'name': 'S&P 500 ETF', 'interval': '1d', 'years': 5},
    '2': {'ticker': 'EURUSD=X', 'name': 'EUR/USD', 'interval': '1d', 'years': 5},
    '3': {'ticker': 'BTC-USD', 'name': 'Bitcoin', 'interval': '1d', 'years': 5},
    '4': {'ticker': 'SPY', 'name': 'S&P 500 ETF (1h)', 'interval': '1h', 'years': 1.9},
    '5': {'ticker': 'BTC-USD', 'name': 'Bitcoin (1h)', 'interval': '1h', 'years': 1.9},
}

# ============================================================================
# UTILITAIRES CACHE
# ============================================================================

def load_cache():
    """Charge le cache des optimisations"""
    if os.path.exists(CONFIG['cache_file']):
        try:
            with open(CONFIG['cache_file'], 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_cache(cache):
    """Sauvegarde le cache"""
    with open(CONFIG['cache_file'], 'w') as f:
        json.dump(cache, f, indent=2)

def get_cache_key(symbol, start, end, params):
    """Génère une clé unique pour le cache"""
    key = f"{symbol}_{start}_{end}_{str(params)}"
    return hashlib.md5(key.encode()).hexdigest()

# ============================================================================
# CHARGEMENT DONNÉES
# ============================================================================

# ============================================================================
# CHARGEMENT DONNÉES
# ============================================================================

class PandasDataExtended(bt.feeds.PandasData):
    """Extension de PandasData pour inclure les indicateurs custom"""
    
    lines = ('rsi', 'fast_sma', 'slow_sma', 'fast_ema', 'adx',)
    
    params = (
        ('rsi', 'RSI'),
        ('fast_sma', 'FastSMA'),
        ('slow_sma', 'SlowSMA'),
        ('fast_ema', 'FastEMA'),
        ('adx', 'ADX'),
    )


def fetch_data(symbol, start_date, end_date, interval='1d'):
    """Charge les données Yahoo Finance"""
    
    # Ajustement pour intervalle 1h (limite 730 jours)
    if interval == '1h':
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if isinstance(end_date, str) else end_date
        start_dt = datetime.strptime(start_date, '%Y-%m-%d') if isinstance(start_date, str) else start_date
        
        if (end_dt - start_dt).days > 720:
            start_dt = end_dt - timedelta(days=720)
            start_date = start_dt.strftime('%Y-%m-%d')
            print(f"   ⚠️  Limite yfinance : ajusté à {start_date}")
    
    print(f"📥 Téléchargement {symbol} ({start_date} → {end_date})...")
    
    data = yf.download(symbol, start=start_date, end=end_date, interval=interval, progress=False)
    
    if data.empty:
        raise ValueError(f"Aucune donnée disponible pour {symbol}")
    
    # Standardiser
    df = data.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)
    df.columns = [col.lower() for col in df.columns]
    
    # Backtrader nécessite ces noms de colonnes exacts
    df = df.rename(columns={
        'open': 'Open',
        'high': 'High', 
        'low': 'Low',
        'close': 'Close',
        'volume': 'Volume'
    })
    
    print(f"✓ {len(df)} barres chargées")
    
    return df

# ============================================================================
# CALCUL INDICATEURS (pour méthode manuelle)
# ============================================================================

def calculate_indicators(df, rsi_length, fast_ma, slow_ma):
    """Calcule les indicateurs avec TA-Lib (pour méthode manuelle)"""
    
    df = df.copy()
    
    # Utiliser les colonnes capitalisées
    close = df['Close'].values
    high = df['High'].values
    low = df['Low'].values
    
    # RSI
    df['rsi'] = ta.RSI(close, timeperiod=rsi_length)
    
    # Moving Averages
    df['fast_sma'] = ta.SMA(close, timeperiod=fast_ma)
    df['slow_sma'] = ta.SMA(close, timeperiod=slow_ma)
    df['fast_ema'] = ta.EMA(close, timeperiod=fast_ma)
    df['fast_ema_slope'] = df['fast_ema'].diff()
    
    # ADX
    df['adx'] = ta.ADX(high, low, close, timeperiod=14)
    
    return df

def generate_signals(df, rsi_oversold, adx_threshold):
    """Génère les signaux (pour méthode manuelle)"""
    
    required_cols = ['rsi', 'fast_sma', 'slow_sma', 'fast_ema_slope', 'adx']
    missing = [col for col in required_cols if col not in df.columns]
    if missing:
        raise ValueError(f"Indicateurs manquants : {missing}")
    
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

# ============================================================================
# BACKTESTING MANUEL
# ============================================================================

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
        current_equity = capital + (position * row['Close'] if in_position else 0)
        equity.append(current_equity)
        
        # Entrée
        if entries.iloc[i] and not in_position and capital > 0 and not pd.isna(row['adx']):
            position = (capital * (1 - CONFIG['commission'])) / row['Close']
            capital = 0
            in_position = True
            trades.append({'entry_idx': i, 'entry_price': row['Close']})
        
        # Sortie
        elif exits.iloc[i] and in_position:
            capital = position * row['Close'] * (1 - CONFIG['commission'])
            position = 0
            in_position = False
            if trades:
                trades[-1]['exit_idx'] = i
                trades[-1]['exit_price'] = row['Close']
                trades[-1]['pnl'] = capital - CONFIG['initial_capital']
    
    # Clôturer si position ouverte
    if in_position:
        final = position * df_with_indicators.iloc[-1]['Close'] * (1 - CONFIG['commission'])
        equity[-1] = final
    
    return {
        'equity': pd.Series(equity, index=df.index),
        'trades': trades,
        'final_value': equity[-1]
    }

# ============================================================================
# STRATÉGIE BACKTRADER (VERSION CORRIGÉE)
# ============================================================================

# ============================================================================
# STRATÉGIE BACKTRADER (VERSION AVEC INDICATEURS PRÉ-CALCULÉS)
# ============================================================================

class NoNameStrategyPreCalculated(bt.Strategy):
    """Stratégie NoName utilisant des indicateurs pré-calculés avec TA-Lib"""
    
    params = (
        ('rsi_oversold', 20),
        ('adx_threshold', 20),
        ('debug', False),
    )
    
    def __init__(self):
        """Initialisation - Lire les indicateurs depuis les colonnes"""
        
        # Lire les indicateurs pré-calculés
        self.rsi = self.data.rsi
        self.fast_sma = self.data.fast_sma
        self.slow_sma = self.data.slow_sma
        self.fast_ema = self.data.fast_ema
        self.adx = self.data.adx
        
        # Croisements
        self.cross = bt.indicators.CrossOver(self.fast_sma, self.slow_sma)
        
        # Variables
        self.trade_count = 0
    
    def next(self):
        """Logique de trading"""
        
        # État actuel
        in_position = self.position.size > 0
        
        # === CONDITION D'ENTRÉE ===
        # Condition 1: RSI oversold
        entry_rsi = self.rsi[0] < self.params.rsi_oversold
        
        # Condition 2: Croisement haussier + ADX fort + pente positive
        fast_ema_slope = self.fast_ema[0] - self.fast_ema[-1]
        entry_cross = (
            self.cross[0] > 0 and
            self.adx[0] > self.params.adx_threshold and
            fast_ema_slope > 0
        )
        
        # === CONDITION DE SORTIE ===
        exit_cross = (
            self.cross[0] < 0 and
            self.adx[0] < self.params.adx_threshold
        )
        
        # === EXÉCUTION ===
        # SORTIE d'abord (priorité)
        if in_position and exit_cross:
            self.close()
            if self.params.debug:
                print(f"SELL @ {self.data.datetime.date(0)} | Price: {self.data.close[0]:.2f}")
        
        # ENTRÉE seulement si PAS en position
        elif not in_position and (entry_rsi or entry_cross):
            cash = self.broker.getcash()
            size = cash / self.data.close[0] * 0.998
            if size > 0:
                self.buy(size=size)
                self.trade_count += 1
                if self.params.debug:
                    print(f"BUY  @ {self.data.datetime.date(0)} | Price: {self.data.close[0]:.2f} | RSI: {self.rsi[0]:.1f}")


class NoNameStrategy(bt.Strategy):
    """Stratégie NoName pour Backtrader - Version simplifiée"""
    
    params = (
        ('rsi_length', 14),
        ('rsi_oversold', 20),
        ('fast_ma', 23),
        ('slow_ma', 123),
        ('adx_threshold', 20),
        ('debug', False),
    )
    
    def __init__(self):
        """Initialisation des indicateurs"""
        
        # RSI avec TA-Lib pour cohérence
        self.rsi = bt.indicators.RSI(
            self.data.close,
            period=self.params.rsi_length
        )
        
        # Moving Averages
        self.fast_sma = bt.indicators.SimpleMovingAverage(
            self.data.close,
            period=self.params.fast_ma
        )
        self.slow_sma = bt.indicators.SimpleMovingAverage(
            self.data.close,
            period=self.params.slow_ma
        )
        self.fast_ema = bt.indicators.ExponentialMovingAverage(
            self.data.close,
            period=self.params.fast_ma
        )
        
        # ADX
        self.adx = bt.indicators.AverageDirectionalMovementIndex(
            self.data,
            period=14
        )
        
        # Croisements (simplifié)
        self.cross = bt.indicators.CrossOver(self.fast_sma, self.slow_sma)
        
        # Variables
        self.trade_count = 0
    
    def next(self):
        """Logique de trading - VERSION SIMPLIFIÉE"""
        
        # Vérifier que les indicateurs sont prêts (pas de NaN)
        if len(self) < max(self.params.slow_ma, 14):
            return
        
        # État actuel - CRITIQUE: Vérifier la position actuelle
        in_position = self.position.size > 0
        
        # === CONDITION D'ENTRÉE ===
        # Condition 1: RSI oversold
        entry_rsi = self.rsi[0] < self.params.rsi_oversold
        
        # Condition 2: Croisement haussier + ADX fort + pente positive
        fast_ema_slope = self.fast_ema[0] - self.fast_ema[-1]
        entry_cross = (
            self.cross[0] > 0 and  # Croisement haussier
            self.adx[0] > self.params.adx_threshold and
            fast_ema_slope > 0
        )
        
        # === CONDITION DE SORTIE ===
        # Croisement baissier + ADX faible
        exit_cross = (
            self.cross[0] < 0 and  # Croisement baissier
            self.adx[0] < self.params.adx_threshold
        )
        
        # === EXÉCUTION ===
        # SORTIE d'abord (priorité)
        if in_position and exit_cross:
            self.close()
            if self.params.debug:
                print(f"SELL @ {self.data.datetime.date(0)} | Price: {self.data.close[0]:.2f}")
        
        # ENTRÉE seulement si PAS en position
        elif not in_position and (entry_rsi or entry_cross):
            # CRITIQUE: Acheter 100% du capital disponible
            cash = self.broker.getcash()
            size = cash / self.data.close[0] * 0.998  # Marge pour commission
            if size > 0:
                self.buy(size=size)
                self.trade_count += 1
                if self.params.debug:
                    print(f"BUY  @ {self.data.datetime.date(0)} | Price: {self.data.close[0]:.2f} | RSI: {self.rsi[0]:.1f}")

# ============================================================================
# BACKTESTING BACKTRADER
# ============================================================================

def backtest_backtrader(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold, debug=False):
    """Backtest avec Backtrader - Indicateurs pré-calculés avec TA-Lib"""
    
    # PRÉ-CALCULER les indicateurs avec TA-Lib (pour cohérence avec manuel)
    df_with_ind = df.copy()
    
    close = df_with_ind['Close'].values
    high = df_with_ind['High'].values
    low = df_with_ind['Low'].values
    
    # Calculer avec TA-Lib
    df_with_ind['RSI'] = ta.RSI(close, timeperiod=rsi_length)
    df_with_ind['FastSMA'] = ta.SMA(close, timeperiod=fast_ma)
    df_with_ind['SlowSMA'] = ta.SMA(close, timeperiod=slow_ma)
    df_with_ind['FastEMA'] = ta.EMA(close, timeperiod=fast_ma)
    df_with_ind['ADX'] = ta.ADX(high, low, close, timeperiod=14)
    
    # Créer un cerebro
    cerebro = bt.Cerebro()
    
    # Ajouter la stratégie avec paramètres
    cerebro.addstrategy(
        NoNameStrategyPreCalculated,  # Nouvelle stratégie qui lit les colonnes
        rsi_oversold=rsi_oversold,
        adx_threshold=adx_threshold,
        debug=debug
    )
    
    # Préparer les données pour Backtrader (avec indicateurs en colonnes)
    data = PandasDataExtended(
        dataname=df_with_ind,
        datetime=None,
        open='Open',
        high='High',
        low='Low',
        close='Close',
        volume='Volume',
        openinterest=-1
    )
    
    cerebro.adddata(data)
    
    # Configuration
    cerebro.broker.setcash(CONFIG['initial_capital'])
    cerebro.broker.setcommission(commission=CONFIG['commission'])
    
    # CRITIQUE: Exécuter les ordres à la clôture (comme la méthode manuelle)
    cerebro.broker.set_coc(True)
    
    # CRITIQUE: Désactiver slippage
    cerebro.broker.set_slippage_perc(0.0)
    
    # Ajouter analyseurs
    cerebro.addanalyzer(bt.analyzers.SharpeRatio, _name='sharpe', riskfreerate=0.0)
    cerebro.addanalyzer(bt.analyzers.Returns, _name='returns')
    cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name='trades')
    
    # Exécuter
    try:
        results = cerebro.run()
        strat = results[0]
        
        # Extraire les résultats
        final_value = cerebro.broker.getvalue()
        
        # Analyseurs
        sharpe = strat.analyzers.sharpe.get_analysis().get('sharperatio', 0)
        if sharpe is None:
            sharpe = 0
        
        returns = strat.analyzers.returns.get_analysis()
        total_return = returns.get('rtot', 0) * 100
        
        trades_analysis = strat.analyzers.trades.get_analysis()
        num_trades = trades_analysis.get('total', {}).get('closed', 0)
        
        if debug:
            print(f"\n📊 Résultat Backtrader:")
            print(f"   Trades: {num_trades}")
            print(f"   Final: ${final_value:.2f}")
            print(f"   Return: {total_return:.2f}%")
        
        return {
            'cerebro': cerebro,
            'strategy': strat,
            'final_value': final_value,
            'total_return': total_return,
            'sharpe': sharpe,
            'num_trades': num_trades
        }
    except Exception as e:
        if debug:
            print(f"❌ Erreur backtest: {e}")
        return None

# ============================================================================
# OPTIMISATION
# ============================================================================

def optimize_strategy(df, symbol, param_ranges=None, use_cache=True):
    """Optimise les paramètres avec Backtrader"""
    
    if param_ranges is None:
        # Adapter selon le timeframe
        if len(df) > 10000:
            param_ranges = {
                'rsi_length': [5, 7, 10, 14],
                'rsi_oversold': [20, 25, 30, 35],
                'fast_ma': [5, 10, 15, 20, 30],
                'slow_ma': [25, 50, 75, 100, 150],
                'adx_threshold': [10, 15, 20, 25]
            }
        else:
            param_ranges = {
                'rsi_length': [7, 14, 21],
                'rsi_oversold': [15, 20, 25, 30],
                'fast_ma': [10, 15, 23, 30, 50],
                'slow_ma': [50, 100, 123, 150, 200],
                'adx_threshold': [15, 20, 25, 30]
            }
    
    # Vérifier cache
    if use_cache:
        cache = load_cache()
        cache_key = get_cache_key(symbol, str(df.index[0]), str(df.index[-1]), param_ranges)
        
        if cache_key in cache:
            print("📦 Cache trouvé - Chargement des paramètres optimaux")
            return cache[cache_key]
    
    print("\n🔍 Optimisation avec Backtrader...")
    total_combinations = np.prod([len(v) for v in param_ranges.values()])
    print(f"   Espace: {total_combinations} combinaisons")
    
    results = []
    tested = 0
    valid = 0
    
    for rsi_len in param_ranges['rsi_length']:
        for rsi_os in param_ranges['rsi_oversold']:
            for fast in param_ranges['fast_ma']:
                for slow in param_ranges['slow_ma']:
                    if fast >= slow:
                        continue
                    
                    for adx in param_ranges['adx_threshold']:
                        tested += 1
                        
                        # Afficher progression tous les 10%
                        if tested % max(1, total_combinations // 10) == 0:
                            pct = tested / total_combinations * 100
                            print(f"   Progress: {tested}/{total_combinations} ({pct:.0f}%) - Valid: {valid}")
                        
                        try:
                            result = backtest_backtrader(df, rsi_len, rsi_os, fast, slow, adx, debug=False)
                            
                            if result and result['num_trades'] > 0:
                                valid += 1
                                results.append({
                                    'rsi_length': rsi_len,
                                    'rsi_oversold': rsi_os,
                                    'fast_ma': fast,
                                    'slow_ma': slow,
                                    'adx_threshold': adx,
                                    'sharpe': result['sharpe'],
                                    'return': result['total_return'],
                                    'trades': result['num_trades']
                                })
                        except Exception as e:
                            pass
    
    print(f"\n   Total testé: {tested}")
    print(f"   Résultats valides: {valid}")
    
    if not results:
        print("\n❌ Aucun résultat valide")
        print("\n🔬 Mode Debug - Test avec paramètres par défaut:")
        result = backtest_backtrader(df, 14, 20, 23, 123, 20, debug=True)
        return None
    
    # Meilleur Sharpe
    results_df = pd.DataFrame(results)
    best = results_df.loc[results_df['sharpe'].idxmax()]
    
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
            'params': {
                'rsi_length': int(best['rsi_length']),
                'rsi_oversold': int(best['rsi_oversold']),
                'fast_ma': int(best['fast_ma']),
                'slow_ma': int(best['slow_ma']),
                'adx_threshold': int(best['adx_threshold'])
            },
            'sharpe': float(best['sharpe']),
            'return': float(best['return']),
            'trades': int(best['trades'])
        }
        save_cache(cache)
    
    return cache[cache_key]

# ============================================================================
# COMPARAISON
# ============================================================================

def compare_methods(df, params):
    """Compare TA-Lib Manuel vs Backtrader"""
    
    print("\n" + "="*70)
    print("COMPARAISON DES MÉTHODES")
    print("="*70)
    
    # Extraire les paramètres
    rsi_length = params['rsi_length']
    rsi_oversold = params['rsi_oversold']
    fast_ma = params['fast_ma']
    slow_ma = params['slow_ma']
    adx_threshold = params['adx_threshold']
    
    # Méthode 1: Manuel
    print("\n1️⃣  TA-Lib Manuel...")
    manual = backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    
    manual_return = (manual['final_value'] / CONFIG['initial_capital'] - 1) * 100
    manual_trades = len([t for t in manual['trades'] if 'exit_idx' in t])
    
    equity_series = manual['equity'].pct_change().dropna()
    manual_sharpe = np.sqrt(252) * equity_series.mean() / equity_series.std() if equity_series.std() > 0 else 0
    
    print(f"   ✓ Rendement: {manual_return:.2f}%")
    print(f"   ✓ Trades: {manual_trades}")
    print(f"   ✓ Sharpe: {manual_sharpe:.3f}")
    
    # Méthode 2: Backtrader
    print("\n2️⃣  Backtrader...")
    bt_result = backtest_backtrader(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold, debug=True)
    
    if not bt_result:
        print("❌ Backtest Backtrader échoué")
        return None
    
    print(f"   ✓ Rendement: {bt_result['total_return']:.2f}%")
    print(f"   ✓ Trades: {bt_result['num_trades']}")
    print(f"   ✓ Sharpe: {bt_result['sharpe']:.3f}")
    
    # Diagnostic des signaux
    df_test = calculate_indicators(df, rsi_length, fast_ma, slow_ma)
    entries, exits = generate_signals(df_test, rsi_oversold, adx_threshold)
    
    print(f"\n🔍 Diagnostic des signaux:")
    print(f"   • Total signaux d'entrée: {entries.sum()}")
    print(f"   • Total signaux de sortie: {exits.sum()}")
    print(f"   • Signaux conflictuels (entry & exit même jour): {(entries & exits).sum()}")
    
    # Comparaison
    print("\n" + "="*70)
    print("ANALYSE")
    print("="*70)
    
    return_diff = abs(bt_result['total_return'] - manual_return)
    trades_diff = abs(bt_result['num_trades'] - manual_trades)
    sharpe_diff = abs(bt_result['sharpe'] - manual_sharpe)
    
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
    
    return {
        'manual': {'return': manual_return, 'trades': manual_trades, 'sharpe': manual_sharpe},
        'backtrader': {'return': bt_result['total_return'], 'trades': bt_result['num_trades'], 'sharpe': bt_result['sharpe']},
        'coherent': is_coherent
    }

# ============================================================================
# VISUALISATION
# ============================================================================

def plot_comparison(df, params, symbol_name):
    """Graphiques de comparaison"""
    
    # Extraire les paramètres
    rsi_length = params['rsi_length']
    rsi_oversold = params['rsi_oversold']
    fast_ma = params['fast_ma']
    slow_ma = params['slow_ma']
    adx_threshold = params['adx_threshold']
    
    manual = backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    bt_result = backtest_backtrader(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    
    if not bt_result:
        print("❌ Impossible de générer les graphiques")
        return None
    
    fig, axes = plt.subplots(2, 2, figsize=(16, 10))
    fig.suptitle(f'NoName Strategy - {symbol_name}', fontsize=16, fontweight='bold')
    
    # Équité Manuel
    ax1 = axes[0, 0]
    manual['equity'].plot(ax=ax1, color='#3498db', linewidth=2)
    ax1.set_title('Équité - TA-Lib Manuel', fontweight='bold')
    ax1.set_ylabel('Équité ($)')
    ax1.grid(alpha=0.3)
    
    # Équité Backtrader (approximation)
    ax2 = axes[0, 1]
    bt_equity = pd.Series([CONFIG['initial_capital'], bt_result['final_value']], 
                          index=[df.index[0], df.index[-1]])
    bt_equity.plot(ax=ax2, color='#e74c3c', linewidth=2, marker='o')
    ax2.set_title('Équité - Backtrader (approximation)', fontweight='bold')
    ax2.set_ylabel('Équité ($)')
    ax2.grid(alpha=0.3)
    
    # Comparaison rendements
    ax3 = axes[1, 0]
    methods = ['Manuel', 'Backtrader']
    returns = [
        (manual['final_value'] / CONFIG['initial_capital'] - 1) * 100,
        bt_result['total_return']
    ]
    colors = ['#3498db', '#e74c3c']
    bars = ax3.bar(methods, returns, color=colors, alpha=0.7, edgecolor='black')
    ax3.set_title('Rendement Total', fontweight='bold')
    ax3.set_ylabel('Rendement (%)')
    ax3.axhline(0, color='black', linewidth=0.5)
    ax3.grid(alpha=0.3, axis='y')
    
    for bar in bars:
        height = bar.get_height()
        ax3.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.1f}%', ha='center', va='bottom' if height > 0 else 'top',
                fontweight='bold')
    
    # Comparaison trades
    ax4 = axes[1, 1]
    trades = [
        len([t for t in manual['trades'] if 'exit_idx' in t]),
        bt_result['num_trades']
    ]
    bars = ax4.bar(methods, trades, color=colors, alpha=0.7, edgecolor='black')
    ax4.set_title('Nombre de Trades', fontweight='bold')
    ax4.set_ylabel('Trades')
    ax4.grid(alpha=0.3, axis='y')
    
    for bar in bars:
        height = bar.get_height()
        ax4.text(bar.get_x() + bar.get_width()/2., height,
                f'{int(height)}', ha='center', va='bottom',
                fontweight='bold')
    
    plt.tight_layout()
    return fig

# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*70)
    print("NONAME STRATEGY - TA-LIB vs BACKTRADER")
    print("="*70)
    
    # Menu actifs
    print("\nActifs disponibles:")
    for key, info in SYMBOLS.items():
        print(f"  {key}. {info['name']}")
    
    choice = input("\nVotre choix (1-5): ").strip()
    
    if choice not in SYMBOLS:
        choice = '1'
    
    symbol_info = SYMBOLS[choice]
    
    # Charger données
    end_date = datetime.now()
    start_date = end_date - timedelta(days=int(symbol_info['years']*365))
    
    df = fetch_data(
        symbol_info['ticker'],
        start_date.strftime('%Y-%m-%d'),
        end_date.strftime('%Y-%m-%d'),
        symbol_info['interval']
    )
    
    # Optimiser
    optimization = optimize_strategy(df, symbol_info['ticker'])
    
    if optimization:
        # Comparer
        params = optimization['params']
        comparison = compare_methods(df, params)
        
        if comparison:
            # Visualiser
            fig = plot_comparison(df, params, symbol_info['name'])
            if fig:
                filename = f"noname_bt_{symbol_info['ticker'].replace('=', '_').replace('-', '_')}.png"
                plt.savefig(filename, dpi=300, bbox_inches='tight')
                print(f"\n✓ Graphiques: {filename}")
                plt.show()
    
    print("\n✅ Terminé !")