"""
NoName Trading Strategy - Comparaison TA-Lib Manuel vs PyAlgoTrade
Version 3.0 - Correction des indicateurs + CohÃ©rence avec autres implÃ©mentations
"""

import pandas as pd
import numpy as np
import talib as ta
from pyalgotrade import strategy
from pyalgotrade.barfeed import yahoofeed
from pyalgotrade.technical import ma, rsi
from pyalgotrade.stratanalyzer import sharpe, returns, trades, drawdown
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import yfinance as yf
import json
import hashlib
import os
import warnings
import tempfile

warnings.filterwarnings('ignore')

# ============================================================================
# CONFIGURATION
# ============================================================================

CONFIG = {
    'initial_capital': 1000,
    'commission': 0.0002,
    'cache_file': 'optimization_cache_pyalgo.json'
}

SYMBOLS = {
    '1': {'ticker': 'SPY', 'name': 'S&P 500 ETF', 'interval': '1d', 'years': 5},
    '2': {'ticker': 'EURUSD=X', 'name': 'EUR/USD', 'interval': '1d', 'years': 5},
    '3': {'ticker': 'BTC-USD', 'name': 'Bitcoin', 'interval': '1d', 'years': 5},
    '4': {'ticker': 'SPY', 'name': 'S&P 500 ETF (1h)', 'interval': '1h', 'years': 1.9},
    '5': {'ticker': 'BTC-USD', 'name': 'Bitcoin (1h)', 'interval': '1h', 'years': 1.9},
}

# ============================================================================
# CACHE
# ============================================================================

def load_cache():
    if os.path.exists(CONFIG['cache_file']):
        try:
            with open(CONFIG['cache_file'], 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_cache(cache):
    with open(CONFIG['cache_file'], 'w') as f:
        json.dump(cache, f, indent=2)

def get_cache_key(symbol, start, end, params):
    key = f"{symbol}_{start}_{end}_{str(params)}"
    return hashlib.md5(key.encode()).hexdigest()

# ============================================================================
# CHARGEMENT DONNÃ‰ES
# ============================================================================

def fetch_data(symbol, start_date, end_date, interval='1d'):
    """Charge les donnÃ©es Yahoo Finance"""
    
    if interval == '1h':
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') if isinstance(end_date, str) else end_date
        start_dt = datetime.strptime(start_date, '%Y-%m-%d') if isinstance(start_date, str) else start_date
        
        if (end_dt - start_dt).days > 720:
            start_dt = end_dt - timedelta(days=720)
            start_date = start_dt.strftime('%Y-%m-%d')
            print(f"   âš ï¸�  Limite yfinance : ajustÃ© Ã  {start_date}")
    
    print(f"ðŸ“¥ TÃ©lÃ©chargement {symbol} ({start_date} â†’ {end_date})...")
    
    data = yf.download(symbol, start=start_date, end=end_date, interval=interval, progress=False)
    
    if data.empty:
        raise ValueError(f"Aucune donnÃ©e disponible pour {symbol}")
    
    # Standardiser
    df = data.copy()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)
    df.columns = [col.lower() for col in df.columns]
    
    print(f"âœ“ {len(df)} barres chargÃ©es")
    
    return df

# ============================================================================
# CALCUL INDICATEURS (SÃ‰PARATION PROPRE)
# ============================================================================

def calculate_indicators(df, rsi_length, fast_ma, slow_ma):
    """Calcule les indicateurs avec TA-Lib"""
    df = df.copy()
    
    close = df['close'].values
    high = df['high'].values
    low = df['low'].values
    
    df['rsi'] = ta.RSI(close, timeperiod=rsi_length)
    df['fast_sma'] = ta.SMA(close, timeperiod=fast_ma)
    df['slow_sma'] = ta.SMA(close, timeperiod=slow_ma)
    df['fast_ema'] = ta.EMA(close, timeperiod=fast_ma)
    df['fast_ema_slope'] = df['fast_ema'].diff()
    df['adx'] = ta.ADX(high, low, close, timeperiod=14)
    
    return df

def generate_signals(df, rsi_oversold, adx_threshold):
    """GÃ©nÃ¨re les signaux d'entrÃ©e/sortie"""
    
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
        current_equity = capital + (position * row['close'] if in_position else 0)
        equity.append(current_equity)
        
        # EntrÃ©e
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
    
    # ClÃ´turer si position ouverte
    if in_position:
        final = position * df_with_indicators.iloc[-1]['close'] * (1 - CONFIG['commission'])
        equity[-1] = final
    
    return {
        'equity': pd.Series(equity, index=df.index),
        'trades': trades,
        'final_value': equity[-1]
    }

# ============================================================================
# STRATÃ‰GIE PYALGOTRADE (VERSION SIMPLIFIÃ‰E)
# ============================================================================

class NoNameStrategy(strategy.BacktestingStrategy):
    """StratÃ©gie NoName pour PyAlgoTrade - Version simplifiÃ©e sans indicateurs custom"""
    
    def __init__(self, feed, instrument, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold):
        super(NoNameStrategy, self).__init__(feed, CONFIG['initial_capital'])
        
        self.__instrument = instrument
        self.__position = None
        self.__params = {
            'rsi_oversold': rsi_oversold,
            'adx_threshold': adx_threshold
        }
        
        # Indicateurs PyAlgoTrade natifs
        price_series = feed[instrument].getPriceDataSeries()
        self.__rsi = rsi.RSI(price_series, rsi_length)
        self.__fast_sma = ma.SMA(price_series, fast_ma)
        self.__slow_sma = ma.SMA(price_series, slow_ma)
        self.__fast_ema = ma.EMA(price_series, fast_ma)
        
        # Variables pour ADX et slope (calculÃ©s manuellement)
        self.__prev_fast_sma = None
        self.__prev_slow_sma = None
        self.__prev_fast_ema = None
        
        # Suivi
        self.__equity_curve = []
        self.__trades_list = []
        
    def getEquitySeries(self):
        return pd.Series(self.__equity_curve)
    
    def getTradesList(self):
        return self.__trades_list
        
    def onBars(self, bars):
        """Logique de trading exÃ©cutÃ©e Ã  chaque barre"""
        
        try:
            # Mettre Ã  jour l'equity
            self.__equity_curve.append(self.getBroker().getEquity())
            
            # VÃ©rifier la disponibilitÃ© des indicateurs
            if (self.__rsi[-1] is None or self.__fast_sma[-1] is None or 
                self.__slow_sma[-1] is None or self.__fast_ema[-1] is None):
                return
            
            bar = bars[self.__instrument]
            current_price = bar.getPrice()
            
            # Calcul du slope manuel
            fast_ema_slope = 0
            if self.__prev_fast_ema is not None:
                fast_ema_slope = self.__fast_ema[-1] - self.__prev_fast_ema
            
            # Conditions d'entrÃ©e
            rsi_oversold_condition = self.__rsi[-1] < self.__params['rsi_oversold']
            
            bullish_cross = False
            if self.__prev_fast_sma is not None and self.__prev_slow_sma is not None:
                bullish_cross = (
                    self.__fast_sma[-1] > self.__slow_sma[-1] and
                    self.__prev_fast_sma <= self.__prev_slow_sma and
                    fast_ema_slope > 0
                )
            
            # Condition de sortie
            bearish_cross = False
            if self.__prev_fast_sma is not None and self.__prev_slow_sma is not None:
                bearish_cross = (
                    self.__fast_sma[-1] < self.__slow_sma[-1] and
                    self.__prev_fast_sma >= self.__prev_slow_sma
                )
            
            # Gestion des positions
            if self.__position is None:
                if rsi_oversold_condition or bullish_cross:
                    cash = self.getBroker().getCash()
                    shares = int(cash * 0.98 / current_price)
                    if shares > 0:
                        self.__position = self.enterLong(self.__instrument, shares, True)
                        
            elif self.__position is not None and bearish_cross and not self.__position.exitActive():
                self.__position.exitMarket()
                self.__position = None
            
            # Sauvegarder les valeurs prÃ©cÃ©dentes
            self.__prev_fast_sma = self.__fast_sma[-1]
            self.__prev_slow_sma = self.__slow_sma[-1]
            self.__prev_fast_ema = self.__fast_ema[-1]
                
        except Exception as e:
            print(f"âš ï¸�  Erreur dans onBars: {e}")

# ============================================================================
# PRÃ‰PARATION CSV POUR PYALGOTRADE
# ============================================================================

def prepare_csv_for_pyalgotrade(df):
    """PrÃ©pare un CSV compatible PyAlgoTrade"""
    
    try:
        df_export = df.copy().reset_index()
        
        # Identifier la colonne de date
        date_col = None
        for col in df_export.columns:
            if 'date' in str(col).lower() or col == 'index':
                date_col = col
                break
        
        if date_col:
            df_export = df_export.rename(columns={date_col: 'Date'})
        else:
            df_export = df_export.rename(columns={df_export.columns[0]: 'Date'})
        
        # Standardiser le format de date
        df_export['Date'] = pd.to_datetime(df_export['Date'], errors='coerce')
        df_export = df_export.dropna(subset=['Date'])
        df_export['Date'] = df_export['Date'].dt.strftime('%Y-%m-%d')
        
        # Mapping des colonnes
        column_mapping = {
            'open': 'Open',
            'high': 'High', 
            'low': 'Low',
            'close': 'Close',
            'volume': 'Volume',
            'adj_close': 'Adj Close'
        }
        
        for source_col, target_col in column_mapping.items():
            if source_col in df_export.columns:
                df_export = df_export.rename(columns={source_col: target_col})
        
        # VÃ©rifier et crÃ©er les colonnes requises
        required_columns = ['Date', 'Open', 'High', 'Low', 'Close', 'Volume', 'Adj Close']
        
        for col in required_columns:
            if col not in df_export.columns:
                if col == 'Adj Close' and 'Close' in df_export.columns:
                    df_export['Adj Close'] = df_export['Close']
                elif col == 'Volume':
                    df_export['Volume'] = 1000000
                else:
                    return None
        
        # SÃ©lectionner et ordonner les colonnes
        df_export = df_export[required_columns]
        
        # CrÃ©er le fichier temporaire
        temp_file = tempfile.NamedTemporaryFile(mode='w', suffix='.csv', delete=False, encoding='utf-8')
        df_export.to_csv(temp_file.name, index=False, float_format='%.6f')
        temp_file.close()
        
        return temp_file.name
        
    except Exception as e:
        print(f"â�Œ Erreur prÃ©paration CSV: {e}")
        return None

# ============================================================================
# BACKTESTING PYALGOTRADE
# ============================================================================

def backtest_pyalgotrade(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold):
    """Backtest PyAlgoTrade"""
    
    csv_path = None
    try:
        # PrÃ©paration des donnÃ©es
        csv_path = prepare_csv_for_pyalgotrade(df)
        if csv_path is None:
            return None
        
        # Configuration
        feed = yahoofeed.Feed()
        instrument = 'asset'
        feed.addBarsFromCSV(instrument, csv_path)
        
        strat = NoNameStrategy(feed, instrument, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
        
        # Analyseurs
        sharpe_analyzer = sharpe.SharpeRatio()
        returns_analyzer = returns.Returns()
        trades_analyzer = trades.Trades()
        drawdown_analyzer = drawdown.DrawDown()
        
        for analyzer in [sharpe_analyzer, returns_analyzer, trades_analyzer, drawdown_analyzer]:
            strat.attachAnalyzer(analyzer)
        
        # ExÃ©cution
        print("   ExÃ©cution PyAlgoTrade...", end="")
        strat.run()
        print(" âœ“")
        
        # RÃ©sultats
        final_value = strat.getBroker().getEquity()
        total_return = (final_value / CONFIG['initial_capital'] - 1) * 100
        
        sharpe_ratio = sharpe_analyzer.getSharpeRatio(0.05) or 0
        max_drawdown = (drawdown_analyzer.getMaxDrawDown() or 0) * 100
        num_trades = trades_analyzer.getCount()
        winning_trades = trades_analyzer.getProfitableCount()
        win_rate = (winning_trades / num_trades * 100) if num_trades > 0 else 0
        
        return {
            'final_value': final_value,
            'total_return': total_return,
            'sharpe': sharpe_ratio,
            'max_drawdown': max_drawdown,
            'num_trades': num_trades,
            'win_rate': win_rate
        }
        
    except Exception as e:
        print(f" â�Œ Erreur: {e}")
        return None
        
    finally:
        # Nettoyage garantie
        if csv_path and os.path.exists(csv_path):
            try:
                os.unlink(csv_path)
            except:
                pass

# ============================================================================
# OPTIMISATION
# ============================================================================

def optimize_strategy(df, symbol, param_ranges=None, use_cache=True):
    """Optimisation des paramÃ¨tres"""
    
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
    
    # VÃ©rifier cache
    if use_cache:
        cache = load_cache()
        cache_key = get_cache_key(symbol, str(df.index[0]), str(df.index[-1]), param_ranges)
        
        if cache_key in cache:
            print("ðŸ“¦ Cache trouvÃ© - Chargement des paramÃ¨tres optimaux")
            return cache[cache_key]
    
    print("\nðŸ”� Optimisation...")
    total_combinations = np.prod([len(v) for v in param_ranges.values()])
    print(f"   Espace: {total_combinations} combinaisons")
    
    results = []
    tested = 0
    
    for rsi_len in param_ranges['rsi_length']:
        for rsi_os in param_ranges['rsi_oversold']:
            for fast in param_ranges['fast_ma']:
                for slow in param_ranges['slow_ma']:
                    if fast >= slow:
                        continue
                    
                    for adx in param_ranges['adx_threshold']:
                        tested += 1
                        
                        if tested % 50 == 0:
                            pct = tested / total_combinations * 100
                            print(f"   Progress: {tested}/{total_combinations} ({pct:.0f}%)")
                        
                        try:
                            result = backtest_manual(df, rsi_len, rsi_os, fast, slow, adx)
                            
                            manual_return = (result['final_value'] / CONFIG['initial_capital'] - 1) * 100
                            manual_trades = len([t for t in result['trades'] if 'exit_idx' in t])
                            
                            equity_series = result['equity'].pct_change().dropna()
                            manual_sharpe = (
                                np.sqrt(252) * equity_series.mean() / equity_series.std()
                                if equity_series.std() > 0 else 0
                            )
                            
                            if manual_trades > 0:
                                results.append({
                                    'rsi_length': rsi_len,
                                    'rsi_oversold': rsi_os,
                                    'fast_ma': fast,
                                    'slow_ma': slow,
                                    'adx_threshold': adx,
                                    'sharpe': manual_sharpe,
                                    'return': manual_return,
                                    'trades': manual_trades
                                })
                        except Exception:
                            pass
    
    if not results:
        print("â�Œ Aucun rÃ©sultat valide")
        return None
    
    # Meilleur Sharpe
    results_df = pd.DataFrame(results)
    best = results_df.loc[results_df['sharpe'].idxmax()]
    
    print(f"\nðŸ�† Meilleur Sharpe: {best['sharpe']:.3f}")
    print(f"   Rendement: {best['return']:.2f}%")
    print(f"   Trades: {int(best['trades'])}")
    print(f"\n   ParamÃ¨tres:")
    print(f"   â€¢ rsi_length: {int(best['rsi_length'])}")
    print(f"   â€¢ rsi_oversold: {int(best['rsi_oversold'])}")
    print(f"   â€¢ fast_ma: {int(best['fast_ma'])}")
    print(f"   â€¢ slow_ma: {int(best['slow_ma'])}")
    print(f"   â€¢ adx_threshold: {int(best['adx_threshold'])}")
    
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
    """Compare TA-Lib Manuel vs PyAlgoTrade"""
    
    print(f"\n{'='*70}")
    print("COMPARAISON DES MÃ‰THODES")
    print(f"{'='*70}")
    
    # Extraire les paramÃ¨tres
    rsi_length = params['rsi_length']
    rsi_oversold = params['rsi_oversold']
    fast_ma = params['fast_ma']
    slow_ma = params['slow_ma']
    adx_threshold = params['adx_threshold']
    
    # MÃ©thode 1: Manuel
    print(f"\n1ï¸�âƒ£  TA-Lib Manuel...")
    manual = backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    
    manual_return = (manual['final_value'] / CONFIG['initial_capital'] - 1) * 100
    manual_trades = len([t for t in manual['trades'] if 'exit_idx' in t])
    
    equity_series = manual['equity'].pct_change().dropna()
    manual_sharpe = (
        np.sqrt(252) * equity_series.mean() / equity_series.std()
        if equity_series.std() > 0 else 0
    )
    
    print(f"   âœ“ Rendement: {manual_return:7.2f}%")
    print(f"   âœ“ Sharpe: {manual_sharpe:9.3f}")
    print(f"   âœ“ Trades: {manual_trades:8d}")
    
    # MÃ©thode 2: PyAlgoTrade
    print(f"\n2ï¸�âƒ£  MÃ‰THODE PYALGOTRADE")
    pyalgo_result = backtest_pyalgotrade(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    
    if pyalgo_result is None:
        print("   âš ï¸�  PyAlgoTrade Ã©chouÃ© ou non disponible")
        return None
    
    print(f"   âœ“ Rendement: {pyalgo_result['total_return']:7.2f}%")
    print(f"   âœ“ Sharpe: {pyalgo_result['sharpe']:9.3f}")
    print(f"   âœ“ Trades: {pyalgo_result['num_trades']:8d}")
    
    # Analyse de cohÃ©rence
    return_diff = abs(pyalgo_result['total_return'] - manual_return)
    sharpe_diff = abs(pyalgo_result['sharpe'] - manual_sharpe)
    trades_diff = abs(pyalgo_result['num_trades'] - manual_trades)
    
    print(f"\nðŸ“Š ANALYSE DE COHÃ‰RENCE:")
    print(f"   â€¢ Ã‰cart rendement: {return_diff:.2f}%")
    print(f"   â€¢ Ã‰cart Sharpe: {sharpe_diff:.3f}")
    print(f"   â€¢ Ã‰cart trades: {trades_diff}")
    
    # CritÃ¨res adaptatifs
    max_return_diff = 15 if manual_trades > 5 else 25
    max_trades_diff = 2 if manual_trades > 10 else 4
    
    is_coherent = (return_diff <= max_return_diff and 
                  trades_diff <= max_trades_diff)
    
    if is_coherent:
        print(f"âœ… COHÃ‰RENCE CONFIRMÃ‰E")
    else:
        print(f"âš ï¸�  DIFFÃ‰RENCES DÃ‰TECTÃ‰ES")
        if return_diff > max_return_diff:
            print(f"   â€¢ Ã‰cart rendement trop important")
        if trades_diff > max_trades_diff:
            print(f"   â€¢ Ã‰cart trades trop important")
    
    return {
        'manual': {
            'return': manual_return,
            'trades': manual_trades,
            'sharpe': manual_sharpe
        },
        'pyalgotrade': {
            'return': pyalgo_result['total_return'],
            'trades': pyalgo_result['num_trades'],
            'sharpe': pyalgo_result['sharpe']
        },
        'coherent': is_coherent
    }

# ============================================================================
# VISUALISATION
# ============================================================================

def plot_comparison(df, params, symbol_name):
    """Graphiques de comparaison"""
    
    rsi_length = params['rsi_length']
    rsi_oversold = params['rsi_oversold']
    fast_ma = params['fast_ma']
    slow_ma = params['slow_ma']
    adx_threshold = params['adx_threshold']
    
    manual = backtest_manual(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    pyalgo_result = backtest_pyalgotrade(df, rsi_length, rsi_oversold, fast_ma, slow_ma, adx_threshold)
    
    if not pyalgo_result:
        print("â�Œ Impossible de gÃ©nÃ©rer les graphiques")
        return None
    
    fig, axes = plt.subplots(2, 2, figsize=(16, 10))
    fig.suptitle(f'NoName Strategy - {symbol_name}', fontsize=16, fontweight='bold')
    
    # Ã‰quitÃ© Manuel
    ax1 = axes[0, 0]
    manual['equity'].plot(ax=ax1, color='#3498db', linewidth=2)
    ax1.set_title('Ã‰quitÃ© - TA-Lib Manuel', fontweight='bold')
    ax1.set_ylabel('Ã‰quitÃ© ($)')
    ax1.grid(alpha=0.3)
    
    # Ã‰quitÃ© PyAlgoTrade (approximation)
    ax2 = axes[0, 1]
    pyalgo_equity = pd.Series([CONFIG['initial_capital'], pyalgo_result['final_value']], 
                              index=[df.index[0], df.index[-1]])
    pyalgo_equity.plot(ax=ax2, color='#e74c3c', linewidth=2, marker='o')
    ax2.set_title('Ã‰quitÃ© - PyAlgoTrade (approximation)', fontweight='bold')
    ax2.set_ylabel('Ã‰quitÃ© ($)')
    ax2.grid(alpha=0.3)
    
    # Comparaison rendements
    ax3 = axes[1, 0]
    methods = ['Manuel', 'PyAlgoTrade']
    returns = [
        (manual['final_value'] / CONFIG['initial_capital'] - 1) * 100,
        pyalgo_result['total_return']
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
        pyalgo_result['num_trades']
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
    print("NONAME STRATEGY - TA-LIB vs PYALGOTRADE")
    print("="*70)
    
    # Menu actifs
    print("\nActifs disponibles:")
    for key, info in SYMBOLS.items():
        print(f"  {key}. {info['name']}")
    
    choice = input("\nVotre choix (1-5): ").strip()
    
    if choice not in SYMBOLS:
        choice = '1'
    
    symbol_info = SYMBOLS[choice]
    
    # Charger donnÃ©es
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
                filename = f"noname_pyalgo_{symbol_info['ticker'].replace('=', '_').replace('-', '_')}.png"
                plt.savefig(filename, dpi=300, bbox_inches='tight')
                print(f"\nâœ“ Graphiques: {filename}")
                plt.show()
    
    print("\nâœ… TerminÃ© !")
