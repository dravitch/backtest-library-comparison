"""
NoName Trading Strategy - Comparaison de Backtesting avec Données Réelles
Intégration Yahoo Finance avec standardisation des données
"""

#apt-get install -y g++
#!wget http://prdownloads.sourceforge.net/ta-lib/ta-lib-0.4.0-src.tar.gz
#!tar -xzf ta-lib-0.4.0-src.tar.gz
#%cd ta-lib
#!./configure --prefix=/usr
#!make
#!make install
#!pip install TA-Lib

"""
NoName Trading Strategy - Comparaison de Backtesting avec Données Réelles
Intégration Yahoo Finance avec standardisation des données
"""

import pandas as pd
import numpy as np
import talib as ta
from backtesting import Backtest, Strategy
from backtesting.lib import crossover
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
import yfinance as yf
import os

# ============================================================================
# CACHE D'OPTIMISATION
# ============================================================================

import json
import hashlib

def get_cache_key(symbol, start_date, end_date, param_ranges):
    """Génère une clé unique pour le cache"""
    key_string = f"{symbol}_{start_date}_{end_date}_{str(param_ranges)}"
    return hashlib.md5(key_string.encode()).hexdigest()

def load_optimization_cache(cache_file='optimization_cache.json'):
    """Charge le cache des optimisations"""
    if os.path.exists(cache_file):
        try:
            with open(cache_file, 'r') as f:
                return json.load(f)
        except:
            return {}
    return {}

def save_optimization_cache(cache, cache_file='optimization_cache.json'):
    """Sauvegarde le cache des optimisations"""
    with open(cache_file, 'w') as f:
        json.dump(cache, f, indent=2)

# ============================================================================
# CHARGEMENT ET STANDARDISATION DES DONNÉES YAHOO FINANCE
# ============================================================================

def standardize_yahoo_data(data):
    """Standardise les données Yahoo Finance (MultiIndex, colonnes en minuscules)"""
    df = data.copy()
    
    # Gérer le MultiIndex si présent
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)
    
    # Convertir les noms de colonnes en minuscules
    df.columns = [col.lower() for col in df.columns]
    
    # Réinitialiser l'index pour avoir les dates en colonne
    if not isinstance(df.index, pd.RangeIndex):
        df = df.reset_index()
        # Renommer la colonne de date selon ce que yfinance utilise
        if 'Date' in df.columns:
            df = df.rename(columns={'Date': 'datetime'})
        elif 'date' in df.columns:
            df = df.rename(columns={'date': 'datetime'})
        else:
            # Si pas de colonne date, utiliser l'index réinitialisé
            df['datetime'] = pd.to_datetime(df.index)
    
    return df

def validate_yahoo_data(df):
    """Valide la présence des colonnes OHLCV requises"""
    required_columns = ['open', 'high', 'low', 'close', 'volume']
    missing_columns = [col for col in required_columns if col not in df.columns]
    
    if missing_columns:
        raise ValueError(f"Colonnes manquantes dans les données: {missing_columns}")
    
    return True

def fetch_historical_data(symbol, start_date, end_date, interval='1d'):
    """
    Charge les données historiques de Yahoo Finance
    
    Parameters:
    -----------
    symbol : str
        Ticker du symbole (ex: 'SPY', 'BTC-USD', 'EURUSD=X')
    start_date : str
        Date de début (format: 'YYYY-MM-DD')
    end_date : str
        Date de fin (format: 'YYYY-MM-DD')
    interval : str
        Intervalle de temps ('1d', '1h', '30m', etc.)
    
    Returns:
    --------
    DataFrame avec colonnes standardisées en minuscules
    """
    print(f"Téléchargement des données {symbol} de {start_date} à {end_date}...")
    
    # Télécharger les données
    data = yf.download(symbol, start=start_date, end=end_date, interval=interval, progress=False)
    
    if data.empty:
        raise ValueError(f"Aucune donnée disponible pour {symbol}")
    
    # Standardiser les données (gère l'index et les colonnes)
    df = standardize_yahoo_data(data)
    
    # Valider les données
    validate_yahoo_data(df)
    
    # S'assurer que datetime est bien une colonne datetime
    if 'datetime' in df.columns:
        df['datetime'] = pd.to_datetime(df['datetime'])
    else:
        # Fallback: créer datetime à partir de l'index
        df['datetime'] = pd.to_datetime(df.index)
    
    print(f"✓ {len(df)} barres chargées ({df['datetime'].iloc[0].date()} à {df['datetime'].iloc[-1].date()})")
    
    return df

# ============================================================================
# LOGIQUE DE TRADING ISOLÉE
# ============================================================================

class NoNameLogic:
    """Logique pure de la stratégie NoName"""
    
    def __init__(self, rsi_length=14, rsi_oversold=20, fast_ma=23, 
                 slow_ma=123, adx_trend_strength=20, rsi_force_sell=80):
        self.rsi_length = rsi_length
        self.rsi_oversold = rsi_oversold
        self.fast_ma = fast_ma
        self.slow_ma = slow_ma
        self.adx_trend_strength = adx_trend_strength
        self.rsi_force_sell = rsi_force_sell
    
    def calculate_indicators(self, df):
        """Calcule tous les indicateurs techniques"""
        df = df.copy()
        
        # RSI
        df['rsi'] = ta.RSI(df['close'].values, timeperiod=self.rsi_length)
        
        # Moving Averages
        df['fast_sma'] = ta.SMA(df['close'].values, timeperiod=self.fast_ma)
        df['slow_sma'] = ta.SMA(df['close'].values, timeperiod=self.slow_ma)
        df['fast_ema'] = ta.EMA(df['close'].values, timeperiod=self.fast_ma)
        df['slow_ema'] = ta.EMA(df['close'].values, timeperiod=self.slow_ma)
        
        # EMA Slope
        df['fast_ema_slope'] = df['fast_ema'].diff()
        
        # ADX
        df['adx'] = ta.ADX(df['high'].values, df['low'].values, df['close'].values, timeperiod=14)
        
        # Linear Regression
        df['linreg'] = ta.LINEARREG(df['fast_ema'].values, timeperiod=14)
        
        return df
    
    def generate_signals(self, df):
        """Génère les signaux d'achat et de vente"""
        df = df.copy()
        
        # Croisements
        df['bullish_cross'] = (
            (df['fast_sma'] > df['slow_sma']) & 
            (df['fast_sma'].shift(1) <= df['slow_sma'].shift(1)) &
            (df['adx'] > self.adx_trend_strength)
        )
        
        df['bearish_cross'] = (
            (df['fast_sma'] < df['slow_sma']) & 
            (df['fast_sma'].shift(1) >= df['slow_sma'].shift(1)) &
            (df['adx'] < self.adx_trend_strength)
        )
        
        # Signaux d'entrée: RSI oversold OU bullish cross avec EMA slope positif
        df['entry_signal'] = (
            (df['rsi'] < self.rsi_oversold) |
            ((df['bullish_cross']) & (df['fast_ema_slope'] > 0))
        )
        
        # Signal de sortie: bearish cross
        df['exit_signal'] = df['bearish_cross']
        
        return df


# ============================================================================
# MÉTHODE 1: BACKTESTING MANUEL AVEC TA-LIB
# ============================================================================

class ManualBacktest:
    """Backtesting manuel avec gestion détaillée des positions"""
    
    def __init__(self, initial_capital=1000, commission=0.0002):
        self.initial_capital = initial_capital
        self.commission = commission
        self.logic = NoNameLogic()
        
    def run(self, df):
        """Exécute le backtest manuel"""
        df = self.logic.calculate_indicators(df)
        df = self.logic.generate_signals(df)
        
        # Variables de trading
        capital = self.initial_capital
        position = 0
        in_position = False
        trades = []
        equity_curve = []
        
        for i in range(len(df)):
            row = df.iloc[i]
            current_equity = capital + (position * row['close'] if in_position else 0)
            equity_curve.append(current_equity)
            
            # Signal d'achat
            if row['entry_signal'] and not in_position and capital > 0 and not pd.isna(row['adx']):
                # Acheter avec 100% du capital
                position = (capital * (1 - self.commission)) / row['close']
                in_position = True
                
                trades.append({
                    'entry_date': row['datetime'] if 'datetime' in df.columns else i,
                    'entry_price': row['close'],
                    'entry_capital': capital,
                    'type': 'BUY'
                })
                
                capital = 0
            
            # Signal de vente
            elif row['exit_signal'] and in_position:
                # Vendre toute la position
                capital = position * row['close'] * (1 - self.commission)
                
                if len(trades) > 0 and trades[-1]['type'] == 'BUY':
                    trades[-1]['exit_date'] = row['datetime'] if 'datetime' in df.columns else i
                    trades[-1]['exit_price'] = row['close']
                    trades[-1]['exit_capital'] = capital
                    trades[-1]['pnl'] = capital - trades[-1]['entry_capital']
                    trades[-1]['return'] = (capital / trades[-1]['entry_capital'] - 1) * 100
                
                position = 0
                in_position = False
        
        # Clôturer la dernière position si ouverte
        if in_position and len(df) > 0:
            final_value = position * df.iloc[-1]['close'] * (1 - self.commission)
            equity_curve[-1] = final_value
            
            if len(trades) > 0 and 'exit_date' not in trades[-1]:
                trades[-1]['exit_date'] = df.iloc[-1]['datetime'] if 'datetime' in df.columns else len(df)-1
                trades[-1]['exit_price'] = df.iloc[-1]['close']
                trades[-1]['exit_capital'] = final_value
                trades[-1]['pnl'] = final_value - trades[-1]['entry_capital']
                trades[-1]['return'] = (final_value / trades[-1]['entry_capital'] - 1) * 100
        else:
            if not in_position:
                equity_curve[-1] = capital
        
        return self._calculate_metrics(equity_curve, trades, df)
    
    def _calculate_metrics(self, equity_curve, trades, df):
        """Calcule les métriques de performance"""
        equity_series = pd.Series(equity_curve)
        
        final_equity = equity_curve[-1]
        total_return = (final_equity / self.initial_capital - 1) * 100
        
        # Drawdown
        cummax = equity_series.cummax()
        drawdown = (equity_series - cummax) / cummax * 100
        max_drawdown = drawdown.min()
        
        # Trades gagnants/perdants
        completed_trades = [t for t in trades if 'pnl' in t]
        winning_trades = [t for t in completed_trades if t['pnl'] > 0]
        losing_trades = [t for t in completed_trades if t['pnl'] <= 0]
        
        return {
            'method': 'Manual (TA-Lib)',
            'initial_capital': self.initial_capital,
            'final_equity': final_equity,
            'total_return': total_return,
            'max_drawdown': max_drawdown,
            'total_trades': len(completed_trades),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': len(winning_trades) / len(completed_trades) * 100 if completed_trades else 0,
            'avg_win': np.mean([t['pnl'] for t in winning_trades]) if winning_trades else 0,
            'avg_loss': np.mean([t['pnl'] for t in losing_trades]) if losing_trades else 0,
            'equity_curve': equity_curve,
            'trades': trades,
            'df': df
        }


# ============================================================================
# MÉTHODE 2: BACKTESTING LIBRARY
# ============================================================================

class NoNameStrategy(Strategy):
    """Stratégie pour la library backtesting.py"""
    
    rsi_length = 14
    rsi_oversold = 20
    fast_ma = 23
    slow_ma = 123
    adx_trend_strength = 20
    
    def init(self):
        """Initialise les indicateurs"""
        close = self.data.Close
        high = self.data.High
        low = self.data.Low
        
        # Indicateurs
        self.rsi = self.I(ta.RSI, close, self.rsi_length)
        self.fast_sma = self.I(ta.SMA, close, self.fast_ma)
        self.slow_sma = self.I(ta.SMA, close, self.slow_ma)
        self.fast_ema = self.I(ta.EMA, close, self.fast_ma)
        self.slow_ema = self.I(ta.EMA, close, self.slow_ma)
        self.adx = self.I(ta.ADX, high, low, close, 14)
        
    def next(self):
        """Logique de trading à chaque barre"""
        # Vérifier les croisements
        bullish_cross = (
            crossover(self.fast_sma, self.slow_sma) and 
            self.adx[-1] > self.adx_trend_strength
        )
        
        bearish_cross = (
            crossover(self.slow_sma, self.fast_sma) and 
            self.adx[-1] < self.adx_trend_strength
        )
        
        # Calcul du slope
        fast_ema_slope = self.fast_ema[-1] - self.fast_ema[-2] if len(self.fast_ema) > 1 else 0
        
        # Signal d'achat
        if not self.position:
            if (self.rsi[-1] < self.rsi_oversold or 
                (bullish_cross and fast_ema_slope > 0)):
                self.buy()
        
        # Signal de vente
        elif bearish_cross:
            self.position.close()


def create_optimized_strategy_class(best_params):
    """Crée dynamiquement une classe Strategy avec les paramètres optimisés"""
    
    class OptimizedStrategy(Strategy):
        # Paramètres de classe (accès via self.__class__.param)
        rsi_length = best_params['rsi_length']
        rsi_oversold = best_params['rsi_oversold']
        fast_ma = best_params['fast_ma']
        slow_ma = best_params['slow_ma']
        adx_trend_strength = best_params['adx_trend_strength']
        
        def init(self):
            """Initialise les indicateurs"""
            close = self.data.Close
            high = self.data.High
            low = self.data.Low
            
            self.rsi = self.I(ta.RSI, close, self.__class__.rsi_length)
            self.fast_sma = self.I(ta.SMA, close, self.__class__.fast_ma)
            self.slow_sma = self.I(ta.SMA, close, self.__class__.slow_ma)
            self.fast_ema = self.I(ta.EMA, close, self.__class__.fast_ma)
            self.slow_ema = self.I(ta.EMA, close, self.__class__.slow_ma)
            self.adx = self.I(ta.ADX, high, low, close, 14)
            
        def next(self):
            """Logique de trading à chaque barre"""
            # Vérifier les croisements
            bullish_cross = (
                crossover(self.fast_sma, self.slow_sma) and 
                self.adx[-1] > self.__class__.adx_trend_strength
            )
            
            bearish_cross = (
                crossover(self.slow_sma, self.fast_sma) and 
                self.adx[-1] < self.__class__.adx_trend_strength
            )
            
            # Calcul du slope
            fast_ema_slope = self.fast_ema[-1] - self.fast_ema[-2] if len(self.fast_ema) > 1 else 0
            
            # Signal d'achat
            if not self.position:
                if (self.rsi[-1] < self.__class__.rsi_oversold or 
                    (bullish_cross and fast_ema_slope > 0)):
                    self.buy()
            
            # Signal de vente
            elif bearish_cross:
                self.position.close()
    
    return OptimizedStrategy


def run_backtesting_library(df, best_params=None):
    """Exécute le backtest avec la library backtesting.py"""
    # Préparer les données (majuscules requises)
    df_bt = df.copy()
    df_bt = df_bt.rename(columns={
        'open': 'Open',
        'high': 'High',
        'low': 'Low',
        'close': 'Close',
        'volume': 'Volume'
    })
    if 'datetime' in df_bt.columns:
        df_bt.set_index('datetime', inplace=True)
    
    # Utiliser les paramètres optimisés si fournis
    if best_params:
        StrategyClass = create_optimized_strategy_class(best_params)
    else:
        StrategyClass = NoNameStrategy
    
    bt = Backtest(
        df_bt, 
        StrategyClass,
        cash=1000,
        commission=0.0002,
        exclusive_orders=True
    )
    
    stats = bt.run()
    
    return {
        'method': 'Backtesting.py Library',
        'initial_capital': 1000,
        'final_equity': stats['Equity Final [$]'],
        'total_return': stats['Return [%]'],
        'max_drawdown': stats['Max. Drawdown [%]'],
        'total_trades': stats['# Trades'],
        'winning_trades': int(stats['# Trades'] * stats['Win Rate [%]'] / 100) if stats['# Trades'] > 0 else 0,
        'losing_trades': int(stats['# Trades'] * (1 - stats['Win Rate [%]'] / 100)) if stats['# Trades'] > 0 else 0,
        'win_rate': stats['Win Rate [%]'],
        'sharpe_ratio': stats['Sharpe Ratio'] if not pd.isna(stats['Sharpe Ratio']) else 0,
        'stats': stats,
        'bt': bt
    }


# ============================================================================
# OPTIMISATION DES PARAMÈTRES
# ============================================================================

def calculate_sharpe_ratio(returns, risk_free_rate=0.02):
    """Calcule le Sharpe Ratio annualisé"""
    if len(returns) == 0 or returns.std() == 0:
        return -999
    
    excess_returns = returns - (risk_free_rate / 252)  # Daily risk-free rate
    sharpe = np.sqrt(252) * excess_returns.mean() / returns.std()
    return sharpe

def optimize_parameters(df, param_ranges=None, initial_capital=1000, commission=0.0002):
    """
    Optimise les paramètres de la stratégie pour maximiser le Sharpe Ratio
    
    Parameters:
    -----------
    df : DataFrame
        Données OHLCV
    param_ranges : dict
        Plages de paramètres à tester
    
    Returns:
    --------
    dict avec les meilleurs paramètres et métriques
    """
    if param_ranges is None:
        param_ranges = {
            'rsi_length': [7, 14, 21],
            'rsi_oversold': [15, 20, 25, 30],
            'fast_ma': [10, 15, 23, 30, 50],
            'slow_ma': [50, 100, 123, 150, 200],
            'adx_trend_strength': [15, 20, 25, 30]
        }
    
    print("\n" + "="*70)
    print("OPTIMISATION DES PARAMÈTRES (Maximiser Sharpe Ratio)")
    print("="*70)
    print(f"\nEspace de recherche:")
    for param, values in param_ranges.items():
        print(f"  • {param}: {values}")
    
    # Calculer le nombre total de combinaisons
    total_combinations = np.prod([len(v) for v in param_ranges.values()])
    print(f"\n📊 Total de combinaisons à tester: {total_combinations}")
    
    best_sharpe = -999
    best_params = None
    best_results = None
    results_list = []
    
    tested = 0
    print("\n⏳ Optimisation en cours...")
    
    # Tester toutes les combinaisons
    from itertools import product
    
    for rsi_len in param_ranges['rsi_length']:
        for rsi_os in param_ranges['rsi_oversold']:
            for fast in param_ranges['fast_ma']:
                for slow in param_ranges['slow_ma']:
                    for adx in param_ranges['adx_trend_strength']:
                        
                        # Vérifier que fast < slow
                        if fast >= slow:
                            continue
                        
                        tested += 1
                        if tested % 50 == 0:
                            print(f"  Progress: {tested}/{total_combinations} combinaisons testées...")
                        
                        # Créer une instance avec ces paramètres
                        logic = NoNameLogic(
                            rsi_length=rsi_len,
                            rsi_oversold=rsi_os,
                            fast_ma=fast,
                            slow_ma=slow,
                            adx_trend_strength=adx
                        )
                        
                        # Calculer indicateurs et signaux
                        try:
                            df_test = logic.calculate_indicators(df)
                            df_test = logic.generate_signals(df_test)
                            
                            # Simuler le backtest
                            capital = initial_capital
                            position = 0
                            in_position = False
                            equity_curve = []
                            trades_count = 0
                            
                            for i in range(len(df_test)):
                                row = df_test.iloc[i]
                                current_equity = capital + (position * row['close'] if in_position else 0)
                                equity_curve.append(current_equity)
                                
                                if row['entry_signal'] and not in_position and capital > 0 and not pd.isna(row['adx']):
                                    position = (capital * (1 - commission)) / row['close']
                                    capital = 0
                                    in_position = True
                                    trades_count += 1
                                
                                elif row['exit_signal'] and in_position:
                                    capital = position * row['close'] * (1 - commission)
                                    position = 0
                                    in_position = False
                            
                            # Finaliser
                            if in_position:
                                final_equity = position * df_test.iloc[-1]['close'] * (1 - commission)
                            else:
                                final_equity = capital
                            
                            # Calculer les métriques
                            equity_series = pd.Series(equity_curve)
                            returns = equity_series.pct_change().dropna()
                            
                            if trades_count > 0:  # Au moins 1 trade
                                sharpe = calculate_sharpe_ratio(returns)
                                total_return = (final_equity / initial_capital - 1) * 100
                                
                                # Drawdown
                                cummax = equity_series.cummax()
                                drawdown = (equity_series - cummax) / cummax * 100
                                max_dd = drawdown.min()
                                
                                result = {
                                    'rsi_length': rsi_len,
                                    'rsi_oversold': rsi_os,
                                    'fast_ma': fast,
                                    'slow_ma': slow,
                                    'adx_trend_strength': adx,
                                    'sharpe_ratio': sharpe,
                                    'total_return': total_return,
                                    'max_drawdown': max_dd,
                                    'trades': trades_count,
                                    'final_equity': final_equity
                                }
                                
                                results_list.append(result)
                                
                                # Mettre à jour le meilleur
                                if sharpe > best_sharpe:
                                    best_sharpe = sharpe
                                    best_params = {
                                        'rsi_length': rsi_len,
                                        'rsi_oversold': rsi_os,
                                        'fast_ma': fast,
                                        'slow_ma': slow,
                                        'adx_trend_strength': adx
                                    }
                                    best_results = result
                        
                        except Exception as e:
                            # Ignorer les erreurs silencieusement
                            pass
    
    print(f"\n✓ Optimisation terminée: {tested} combinaisons testées")
    print(f"✓ Combinaisons valides: {len(results_list)}")
    
    if best_params is None:
        print("\n❌ Aucune combinaison valide trouvée!")
        return None
    
    # Afficher les meilleurs résultats
    print("\n" + "="*70)
    print("🏆 MEILLEURS PARAMÈTRES TROUVÉS")
    print("="*70)
    print(f"\nSharpe Ratio: {best_sharpe:.3f}")
    print(f"Rendement Total: {best_results['total_return']:.2f}%")
    print(f"Drawdown Max: {best_results['max_drawdown']:.2f}%")
    print(f"Nombre de Trades: {best_results['trades']}")
    print(f"\nParamètres optimaux:")
    for param, value in best_params.items():
        print(f"  • {param}: {value}")
    
    # Top 5 des meilleures combinaisons
    results_df = pd.DataFrame(results_list)
    results_df = results_df.sort_values('sharpe_ratio', ascending=False)
    
    print("\n" + "="*70)
    print("📊 TOP 5 DES MEILLEURES COMBINAISONS")
    print("="*70)
    print(results_df.head(5)[['rsi_length', 'rsi_oversold', 'fast_ma', 'slow_ma', 
                                'adx_trend_strength', 'sharpe_ratio', 'total_return', 
                                'trades']].to_string(index=False))
    
    return {
        'best_params': best_params,
        'best_results': best_results,
        'all_results': results_df
    }


# ============================================================================
# COMPARAISON ET ANALYSE
# ============================================================================

def compare_methods(manual_results, library_results):
    """Compare les résultats des deux méthodes"""
    comparison = pd.DataFrame({
        'Metric': [
            'Capital Initial',
            'Capital Final',
            'Rendement Total (%)',
            'Drawdown Max (%)',
            'Nombre de Trades',
            'Trades Gagnants',
            'Trades Perdants',
            'Taux de Réussite (%)'
        ],
        'Manuel (TA-Lib)': [
            f"${manual_results['initial_capital']:.2f}",
            f"${manual_results['final_equity']:.2f}",
            f"{manual_results['total_return']:.2f}%",
            f"{manual_results['max_drawdown']:.2f}%",
            manual_results['total_trades'],
            manual_results['winning_trades'],
            manual_results['losing_trades'],
            f"{manual_results['win_rate']:.2f}%"
        ],
        'Backtesting.py': [
            f"${library_results['initial_capital']:.2f}",
            f"${library_results['final_equity']:.2f}",
            f"{library_results['total_return']:.2f}%",
            f"{library_results['max_drawdown']:.2f}%",
            library_results['total_trades'],
            library_results['winning_trades'],
            library_results['losing_trades'],
            f"{library_results['win_rate']:.2f}%"
        ]
    })
    
    # Calcul des écarts
    def safe_pct_diff(val1, val2):
        if val1 == 0:
            return 'N/A'
        return f"{((val2 - val1) / abs(val1) * 100):.2f}%"
    
    comparison['Écart (%)'] = [
        '0.00%',
        safe_pct_diff(manual_results['final_equity'], library_results['final_equity']),
        safe_pct_diff(manual_results['total_return'], library_results['total_return']),
        safe_pct_diff(manual_results['max_drawdown'], library_results['max_drawdown']),
        safe_pct_diff(manual_results['total_trades'], library_results['total_trades']),
        safe_pct_diff(manual_results['winning_trades'], library_results['winning_trades']),
        safe_pct_diff(manual_results['losing_trades'], library_results['losing_trades']),
        safe_pct_diff(manual_results['win_rate'], library_results['win_rate'])
    ]
    
    return comparison


def plot_comparison(manual_results, library_results, symbol):
    """Visualise la comparaison des deux méthodes"""
    fig, axes = plt.subplots(2, 2, figsize=(16, 10))
    fig.suptitle(f'Comparaison Backtesting - {symbol}', fontsize=16, fontweight='bold')
    
    # Courbe d'équité
    ax1 = axes[0, 0]
    ax1.plot(manual_results['equity_curve'], label='Manuel (TA-Lib)', linewidth=2, color='#3498db')
    ax1.axhline(y=manual_results['initial_capital'], color='gray', linestyle='--', alpha=0.5, label='Capital Initial')
    ax1.set_title('Courbe d\'Équité - Manuel', fontsize=12, fontweight='bold')
    ax1.set_xlabel('Barres')
    ax1.set_ylabel('Équité ($)')
    ax1.legend()
    ax1.grid(True, alpha=0.3)
    
    # Comparaison des rendements
    ax2 = axes[0, 1]
    methods = ['Manuel\n(TA-Lib)', 'Backtesting.py']
    returns = [manual_results['total_return'], library_results['total_return']]
    colors = ['#2ecc71' if r > 0 else '#e74c3c' for r in returns]
    bars = ax2.bar(methods, returns, color=colors, alpha=0.7, edgecolor='black', linewidth=1.5)
    ax2.set_title('Comparaison des Rendements', fontsize=12, fontweight='bold')
    ax2.set_ylabel('Rendement (%)')
    ax2.axhline(y=0, color='black', linestyle='-', linewidth=1)
    ax2.grid(True, alpha=0.3, axis='y')
    
    # Ajouter les valeurs sur les barres
    for bar in bars:
        height = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.2f}%', ha='center', va='bottom' if height > 0 else 'top',
                fontweight='bold', fontsize=10)
    
    # Comparaison des drawdowns
    ax3 = axes[1, 0]
    drawdowns = [manual_results['max_drawdown'], library_results['max_drawdown']]
    bars = ax3.bar(methods, drawdowns, color=['#e74c3c', '#e67e22'], alpha=0.7, edgecolor='black', linewidth=1.5)
    ax3.set_title('Comparaison des Drawdowns Max', fontsize=12, fontweight='bold')
    ax3.set_ylabel('Drawdown (%)')
    ax3.grid(True, alpha=0.3, axis='y')
    
    for bar in bars:
        height = bar.get_height()
        ax3.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.2f}%', ha='center', va='top',
                fontweight='bold', fontsize=10)
    
    # Comparaison des trades
    ax4 = axes[1, 1]
    x = np.arange(len(methods))
    width = 0.35
    
    winners = [manual_results['winning_trades'], library_results['winning_trades']]
    losers = [manual_results['losing_trades'], library_results['losing_trades']]
    
    bars1 = ax4.bar(x - width/2, winners, width, label='Gagnants', 
                    color='#2ecc71', alpha=0.7, edgecolor='black', linewidth=1.5)
    bars2 = ax4.bar(x + width/2, losers, width, label='Perdants', 
                    color='#e74c3c', alpha=0.7, edgecolor='black', linewidth=1.5)
    
    ax4.set_title('Comparaison des Trades', fontsize=12, fontweight='bold')
    ax4.set_ylabel('Nombre de Trades')
    ax4.set_xticks(x)
    ax4.set_xticklabels(methods)
    ax4.legend()
    ax4.grid(True, alpha=0.3, axis='y')
    
    # Ajouter les valeurs sur les barres
    for bars in [bars1, bars2]:
        for bar in bars:
            height = bar.get_height()
            if height > 0:
                ax4.text(bar.get_x() + bar.get_width()/2., height,
                        f'{int(height)}', ha='center', va='bottom',
                        fontweight='bold', fontsize=9)
    
    plt.tight_layout()
    return fig


# ============================================================================
# MAIN - TESTS AVEC DONNÉES RÉELLES
# ============================================================================

if __name__ == "__main__":
    print("\n" + "="*70)
    print("NONAME STRATEGY - BACKTEST AVEC DONNÉES RÉELLES")
    print("="*70)
    
    # Configuration
    SYMBOLS = {
        '1': {'ticker': 'SPY', 'name': 'S&P 500 ETF', 'interval': '1d'},
        '2': {'ticker': 'EURUSD=X', 'name': 'EUR/USD', 'interval': '1d'},
        '3': {'ticker': 'BTC-USD', 'name': 'Bitcoin', 'interval': '1d'}
    }
    
    print("\nChoisissez un actif à tester:")
    for key, value in SYMBOLS.items():
        print(f"  {key}. {value['name']} ({value['ticker']})")
    
    choice = input("\nVotre choix (1-3): ").strip()
    
    if choice not in SYMBOLS:
        print("Choix invalide, utilisation de SPY par défaut")
        choice = '1'
    
    symbol_info = SYMBOLS[choice]
    symbol = symbol_info['ticker']
    interval = symbol_info['interval']
    
    print("\n" + "="*70)
    print("MODE D'EXÉCUTION")
    print("="*70)
    print("1. Backtest rapide (paramètres par défaut)")
    print("   - Compare Manuel vs Backtesting.py avec paramètres standards")
    print("\n2. Backtest optimisé (1 actif)")
    print("   - Optimise les paramètres (ou charge le cache)")
    print("   - Compare Manuel vs Backtesting.py avec paramètres optimaux")
    print("   - Génère les graphiques détaillés")
    print("\n3. Optimisation multi-actifs + Comparaison complète")
    print("   - Optimise SPY, EUR/USD, BTC-USD")
    print("   - Compare les 2 méthodes pour CHAQUE actif")
    print("   - Tableau récapitulatif des écarts")
    print("   - Identifie les incohérences entre bibliothèques")
    
    mode = input("\nVotre choix (1-3): ").strip()
    
    # Période de test (5 ans)
    end_date = datetime.now()
    start_date = end_date - timedelta(days=5*365)
    
    try:
        if mode == '3':
            # Mode: Optimiser les 3 actifs ET comparer les méthodes
            print("\n" + "="*70)
            print("OPTIMISATION ET COMPARAISON DES 3 ACTIFS")
            print("="*70)
            
            all_optimizations = {}
            all_comparisons = {}
            
            for key, sym_info in SYMBOLS.items():
                print(f"\n{'='*70}")
                print(f"ACTIF: {sym_info['name']} ({sym_info['ticker']})")
                print('='*70)
                
                # Charger les données
                df = fetch_historical_data(
                    sym_info['ticker'], 
                    start_date.strftime('%Y-%m-%d'),
                    end_date.strftime('%Y-%m-%d'),
                    interval=sym_info['interval']
                )
                
                # Optimiser (avec cache)
                optimization = optimize_parameters(
                    df, 
                    sym_info['ticker'],
                    start_date.strftime('%Y-%m-%d'),
                    end_date.strftime('%Y-%m-%d'),
                    use_cache=True
                )
                
                if optimization:
                    best_params = optimization['best_params']
                    all_optimizations[sym_info['ticker']] = {
                        'name': sym_info['name'],
                        'params': best_params,
                        'results': optimization['best_results']
                    }
                    
                    # Exécuter les deux backtests avec paramètres optimaux
                    print(f"\n{'='*70}")
                    print(f"COMPARAISON DES MÉTHODES - {sym_info['name']}")
                    print('='*70)
                    
                    # Méthode 1: Manuel
                    print("\n1. Backtesting Manuel avec TA-Lib...")
                    manual_bt = ManualBacktest(initial_capital=1000, commission=0.0002)
                    manual_bt.logic = NoNameLogic(**best_params)
                    manual_results = manual_bt.run(df)
                    
                    equity_series = pd.Series(manual_results['equity_curve'])
                    returns = equity_series.pct_change().dropna()
                    manual_sharpe = calculate_sharpe_ratio(returns)
                    manual_results['sharpe_ratio'] = manual_sharpe
                    
                    print(f"   ✓ Rendement: {manual_results['total_return']:.2f}%")
                    print(f"   ✓ Trades: {manual_results['total_trades']}")
                    print(f"   ✓ Sharpe: {manual_sharpe:.3f}")
                    
                    # Méthode 2: Library
                    print("\n2. Backtesting avec Library backtesting.py...")
                    library_results = run_backtesting_library(df, best_params)
                    
                    print(f"   ✓ Rendement: {library_results['total_return']:.2f}%")
                    print(f"   ✓ Trades: {library_results['total_trades']}")
                    print(f"   ✓ Sharpe: {library_results['sharpe_ratio']:.3f}")
                    
                    # Calculer les écarts
                    return_diff = abs(library_results['total_return'] - manual_results['total_return'])
                    trades_diff = abs(library_results['total_trades'] - manual_results['total_trades'])
                    sharpe_diff = abs(library_results['sharpe_ratio'] - manual_sharpe)
                    
                    all_comparisons[sym_info['ticker']] = {
                        'name': sym_info['name'],
                        'return_diff': return_diff,
                        'trades_diff': trades_diff,
                        'sharpe_diff': sharpe_diff,
                        'manual_return': manual_results['total_return'],
                        'library_return': library_results['total_return'],
                        'manual_trades': manual_results['total_trades'],
                        'library_trades': library_results['total_trades'],
                        'coherent': return_diff < 5 and trades_diff <= 2
                    }
                    
                    print(f"\n   📊 Écart rendement: {return_diff:.2f}%")
                    print(f"   📊 Écart trades: {trades_diff}")
                    print(f"   📊 Écart Sharpe: {sharpe_diff:.3f}")
                    
                    if return_diff < 5 and trades_diff <= 2:
                        print(f"   ✅ Méthodes COHÉRENTES pour {sym_info['name']}")
                    else:
                        print(f"   ❌ INCOHÉRENCE détectée pour {sym_info['name']}")
            
            # Afficher résumé comparatif des optimisations
            print("\n" + "="*70)
            print("📊 RÉSUMÉ DES PARAMÈTRES OPTIMAUX")
            print("="*70)
            
            summary_data = []
            for ticker, opt in all_optimizations.items():
                summary_data.append({
                    'Actif': opt['name'],
                    'Sharpe': f"{opt['results']['sharpe_ratio']:.3f}",
                    'Rendement': f"{opt['results']['total_return']:.2f}%",
                    'Drawdown': f"{opt['results']['max_drawdown']:.2f}%",
                    'Trades': opt['results']['trades'],
                    'RSI_len': opt['params']['rsi_length'],
                    'RSI_OS': opt['params']['rsi_oversold'],
                    'Fast_MA': opt['params']['fast_ma'],
                    'Slow_MA': opt['params']['slow_ma'],
                    'ADX': opt['params']['adx_trend_strength']
                })
            
            summary_df = pd.DataFrame(summary_data)
            print("\n" + summary_df.to_string(index=False))
            
            # Afficher résumé des comparaisons
            print("\n" + "="*70)
            print("📊 COMPARAISON DES BIBLIOTHÈQUES DE BACKTESTING")
            print("="*70)
            
            comparison_data = []
            for ticker, comp in all_comparisons.items():
                comparison_data.append({
                    'Actif': comp['name'],
                    'Manuel_Return': f"{comp['manual_return']:.2f}%",
                    'Library_Return': f"{comp['library_return']:.2f}%",
                    'Écart_Return': f"{comp['return_diff']:.2f}%",
                    'Manuel_Trades': comp['manual_trades'],
                    'Library_Trades': comp['library_trades'],
                    'Écart_Trades': comp['trades_diff'],
                    'Cohérent': '✅' if comp['coherent'] else '❌'
                })
            
            comparison_df = pd.DataFrame(comparison_data)
            print("\n" + comparison_df.to_string(index=False))
            
            # Conclusions
            coherent_count = sum(1 for c in all_comparisons.values() if c['coherent'])
            total_count = len(all_comparisons)
            
            print("\n" + "="*70)
            print("🎯 CONCLUSIONS")
            print("="*70)
            print(f"\nActifs cohérents: {coherent_count}/{total_count}")
            
            if coherent_count == total_count:
                print("\n✅ Les deux méthodes de backtesting sont COHÉRENTES sur tous les actifs")
                print("   - Vous pouvez utiliser l'une ou l'autre avec confiance")
            elif coherent_count > 0:
                print("\n⚠️  INCOHÉRENCES PARTIELLES détectées")
                print("   - Vérifier l'implémentation pour les actifs non cohérents")
            else:
                print("\n❌ INCOHÉRENCES MAJEURES détectées")
                print("   - Problème systématique dans l'une des implémentations")
            
            # Sauvegarder les résultats
            summary_df.to_csv('optimisation_3_actifs.csv', index=False)
            comparison_df.to_csv('comparaison_backtesting_3_actifs.csv', index=False)
            print("\n✓ Résultats sauvegardés:")
            print("  - optimisation_3_actifs.csv")
            print("  - comparaison_backtesting_3_actifs.csv")
            
        else:
            # Charger les données
            df = fetch_historical_data(
                symbol, 
                start_date.strftime('%Y-%m-%d'),
                end_date.strftime('%Y-%m-%d'),
                interval=interval
            )
            
            print(f"\nPériode: {df['datetime'].iloc[0].date()} à {df['datetime'].iloc[-1].date()}")
            print(f"Prix min: ${df['close'].min():.2f} | Prix max: ${df['close'].max():.2f}")
            
            # Vérifier qu'on a assez de données
            if len(df) < 150:
                print(f"\n⚠ ATTENTION: Seulement {len(df)} barres disponibles")
                print("La stratégie nécessite au moins 123 barres (slow_ma) pour fonctionner")
            
            # Mode optimisation
            if mode == '2':
                optimization = optimize_parameters(
                    df,
                    symbol,
                    start_date.strftime('%Y-%m-%d'),
                    end_date.strftime('%Y-%m-%d'),
                    use_cache=True
                )
                
                if optimization is None:
                    print("\n❌ Échec de l'optimisation, utilisation des paramètres par défaut")
                    best_params = None
                else:
                    best_params = optimization['best_params']
                    
                    # Sauvegarder les résultats d'optimisation
                    optimization['all_results'].to_csv(f'optimization_results_{symbol.replace("=", "_").replace("-", "_")}.csv', index=False)
                    print(f"\n✓ Tous les résultats sauvegardés: optimization_results_{symbol.replace('=', '_').replace('-', '_')}.csv")
            else:
                best_params = None
            
            print("\n" + "="*70)
            print("EXÉCUTION DES BACKTESTS")
            print("="*70)
            
            # Utiliser les paramètres optimisés si disponibles
            if best_params:
                print(f"\n🎯 Utilisation des paramètres optimisés:")
                for param, value in best_params.items():
                    print(f"   {param}: {value}")
            else:
                print(f"\n📌 Utilisation des paramètres par défaut")
                best_params = {
                    'rsi_length': 14,
                    'rsi_oversold': 20,
                    'fast_ma': 23,
                    'slow_ma': 123,
                    'adx_trend_strength': 20
                }
            
            # Méthode 1: Manuel
            print("\n1. Backtesting Manuel avec TA-Lib...")
            manual_bt = ManualBacktest(initial_capital=1000, commission=0.0002)
            manual_bt.logic = NoNameLogic(**best_params)
            manual_results = manual_bt.run(df)
            print(f"   ✓ Rendement: {manual_results['total_return']:.2f}%")
            print(f"   ✓ Drawdown Max: {manual_results['max_drawdown']:.2f}%")
            print(f"   ✓ Trades: {manual_results['total_trades']} (Win: {manual_results['winning_trades']}, Loss: {manual_results['losing_trades']})")
            
            # Calculer Sharpe pour la méthode manuelle
            equity_series = pd.Series(manual_results['equity_curve'])
            returns = equity_series.pct_change().dropna()
            manual_sharpe = calculate_sharpe_ratio(returns)
            print(f"   ✓ Sharpe Ratio: {manual_sharpe:.3f}")
            
            # Méthode 2: Library
            print("\n2. Backtesting avec Library backtesting.py...")
            library_results = run_backtesting_library(df, best_params)
            
            print(f"   ✓ Rendement: {library_results['total_return']:.2f}%")
            print(f"   ✓ Drawdown Max: {library_results['max_drawdown']:.2f}%")
            print(f"   ✓ Trades: {library_results['total_trades']} (Win: {library_results['winning_trades']}, Loss: {library_results['losing_trades']})")
            print(f"   ✓ Sharpe Ratio: {library_results['sharpe_ratio']:.3f}")            
            # Comparaison
            print("\n" + "="*70)
            print("TABLEAU COMPARATIF")
            print("="*70)
            comparison_df = compare_methods(manual_results, library_results)
            print("\n" + comparison_df.to_string(index=False))
            
            # Analyse des écarts
            print("\n" + "="*70)
            print("ANALYSE DES ÉCARTS ET CONCLUSIONS")
            print("="*70)
            
            return_diff = abs(library_results['total_return'] - manual_results['total_return'])
            trades_diff = abs(library_results['total_trades'] - manual_results['total_trades'])
            sharpe_diff = abs(library_results['sharpe_ratio'] - manual_sharpe)
            
            print(f"\n📊 Écart de rendement: {return_diff:.2f} points de pourcentage")
            print(f"📊 Écart de trades: {trades_diff} trades")
            print(f"📊 Écart capital final: ${abs(library_results['final_equity'] - manual_results['final_equity']):.2f}")
            print(f"📊 Écart Sharpe Ratio: {sharpe_diff:.3f}")
            
            if return_diff < 5 and trades_diff <= 2:
                print("\n✅ CONCLUSION: Les méthodes sont TRÈS COHÉRENTES")
                print("   - Les deux implémentations produisent des résultats similaires")
                print("   - Vous pouvez utiliser l'une ou l'autre avec confiance")
            elif return_diff < 15 or trades_diff <= 5:
                print("\n⚠️  CONCLUSION: DIFFÉRENCES MODÉRÉES détectées")
                print("   - Écarts probablement dus aux différences d'exécution")
                print("   - Recommandation: privilégier la méthode Library (plus testée)")
            else:
                print("\n❌ CONCLUSION: DIFFÉRENCES SIGNIFICATIVES détectées")
                print("   - Vérifier la logique de trading dans les deux implémentations")
                print("   - Possibles bugs ou différences de gestion des ordres")
            
            print("\n🔍 Raisons possibles des écarts:")
            print("   • Timing exact de l'exécution des ordres (même barre vs barre suivante)")
            print("   • Gestion des frais de commission (appliqués différemment)")
            print("   • Arrondis dans les calculs (précision float)")
            print("   • Gestion des positions partielles vs complètes")
            print("   • Initialisation des indicateurs (premières barres)")
            
            # Détails des trades
            if manual_results['total_trades'] > 0:
                print("\n" + "="*70)
                print("DÉTAIL DES TRADES (Méthode Manuelle)")
                print("="*70)
                for i, trade in enumerate(manual_results['trades'][:5], 1):
                    if 'pnl' in trade:
                        print(f"\nTrade #{i}:")
                        print(f"  Entrée: {trade['entry_date']} @ ${trade['entry_price']:.2f}")
                        print(f"  Sortie: {trade['exit_date']} @ ${trade['exit_price']:.2f}")
                        print(f"  P&L: ${trade['pnl']:.2f} ({trade['return']:.2f}%)")
                
                if len(manual_results['trades']) > 5:
                    print(f"\n... et {len(manual_results['trades']) - 5} autres trades")
            
            # Visualisation
            print("\n" + "="*70)
            print("Génération des graphiques...")
            fig = plot_comparison(manual_results, library_results, symbol_info['name'])
            filename = f'backtest_comparison_{symbol.replace("=", "_").replace("-", "_")}.png'
            plt.savefig(filename, dpi=300, bbox_inches='tight')
            print(f"✓ Graphiques sauvegardés: {filename}")
            
            plt.show()
        
    except Exception as e:
        print(f"\n❌ Erreur: {e}")
        import traceback
        traceback.print_exc()
        else:
            print("\n❌ CONCLUSION: DIFFÉRENCES SIGNIFICATIVES détectées")
            print("   → Vérifier la logique de trading dans les deux implémentations")
            print("   → Possibles bugs ou différences de gestion des ordres")
        
        print("\n🔍 Raisons possibles des écarts:")
        print("   • Timing exact de l'exécution des ordres (même barre vs barre suivante)")
        print("   • Gestion des frais de commission (appliqués différemment)")
        print("   • Arrondis dans les calculs (précision float)")
        print("   • Gestion des positions partielles vs complètes")
        print("   • Initialisation des indicateurs (premières barres)")
        
        # Détails des trades
        if manual_results['total_trades'] > 0:
            print("\n" + "="*70)
            print("DÉTAIL DES TRADES (Méthode Manuelle)")
            print("="*70)
            for i, trade in enumerate(manual_results['trades'][:5], 1):
                if 'pnl' in trade:
                    print(f"\nTrade #{i}:")
                    print(f"  Entrée: {trade['entry_date']} @ ${trade['entry_price']:.2f}")
                    print(f"  Sortie: {trade['exit_date']} @ ${trade['exit_price']:.2f}")
                    print(f"  P&L: ${trade['pnl']:.2f} ({trade['return']:.2f}%)")
            
            if len(manual_results['trades']) > 5:
                print(f"\n... et {len(manual_results['trades']) - 5} autres trades")
        
        # Visualisation
        print("\n" + "="*70)
        print("Génération des graphiques...")
        fig = plot_comparison(manual_results, library_results, symbol_info['name'])
        filename = f'backtest_comparison_{symbol.replace("=", "_").replace("-", "_")}.png'
        plt.savefig(filename, dpi=300, bbox_inches='tight')
        print(f"✓ Graphiques sauvegardés: {filename}")
        
        plt.show()
        
    except Exception as e:
        print(f"\n❌ Erreur: {e}")
        import traceback
        traceback.print_exc()

    def optimize_parameters(df, symbol, start_date, end_date, param_ranges=None, 
                        initial_capital=1000, commission=0.0002, use_cache=True):
        """
        Optimise les paramètres de la stratégie pour maximiser le Sharpe Ratio
        
        Parameters:
        -----------
        df : DataFrame
            Données OHLCV
        symbol : str
            Symbole de l'actif (pour le cache)
        start_date, end_date : str
            Période (pour le cache)
        param_ranges : dict
            Plages de paramètres à tester
        use_cache : bool
            Utiliser le cache si disponible
        
        Returns:
        --------
        dict avec les meilleurs paramètres et métriques
        """
        if param_ranges is None:
            param_ranges = {
                'rsi_length': [7, 14, 21],
                'rsi_oversold': [15, 20, 25, 30],
                'fast_ma': [10, 15, 23, 30, 50],
                'slow_ma': [50, 100, 123, 150, 200],
                'adx_trend_strength': [15, 20, 25, 30]
            }
        
        # Vérifier le cache
        if use_cache:
            cache = load_optimization_cache()
            cache_key = get_cache_key(symbol, start_date, end_date, param_ranges)
            
            if cache_key in cache:
                print("\n" + "="*70)
                print("📦 OPTIMISATION EN CACHE TROUVÉE")
                print("="*70)
                print(f"Date de l'optimisation: {cache[cache_key].get('date', 'Inconnue')}")
                print(f"\nParamètres optimaux:")
                for param, value in cache[cache_key]['best_params'].items():
                    print(f"  • {param}: {value}")
                print(f"\nSharpe Ratio: {cache[cache_key]['best_results']['sharpe_ratio']:.3f}")
                print(f"Rendement: {cache[cache_key]['best_results']['total_return']:.2f}%")
                print(f"Trades: {cache[cache_key]['best_results']['trades']}")
                
                return cache[cache_key]
        
        print("\n" + "="*70)
        print("OPTIMISATION DES PARAMÈTRES (Maximiser Sharpe Ratio)")
        print("="*70)
        print(f"\nEspace de recherche:")
        for param, values in param_ranges.items():
            print(f"  • {param}: {values}")
        
        # Calculer le nombre total de combinaisons
        total_combinations = np.prod([len(v) for v in param_ranges.values()])
        print(f"\n📊 Total de combinaisons à tester: {total_combinations}")
        
        best_sharpe = -999
        best_params = None
        best_results = None
        results_list = []
        
        tested = 0
        print("\n⏳ Optimisation en cours...")
        
        # Tester toutes les combinaisons
        from itertools import product
        
        for rsi_len in param_ranges['rsi_length']:
            for rsi_os in param_ranges['rsi_oversold']:
                for fast in param_ranges['fast_ma']:
                    for slow in param_ranges['slow_ma']:
                        for adx in param_ranges['adx_trend_strength']:
                            
                            # Vérifier que fast < slow
                            if fast >= slow:
                                continue
                            
                            tested += 1
                            if tested % 50 == 0:
                                print(f"  Progress: {tested}/{total_combinations} combinaisons testées...")
                            
                            # Créer une instance avec ces paramètres
                            logic = NoNameLogic(
                                rsi_length=rsi_len,
                                rsi_oversold=rsi_os,
                                fast_ma=fast,
                                slow_ma=slow,
                                adx_trend_strength=adx
                            )
                            
                            # Calculer indicateurs et signaux
                            try:
                                df_test = logic.calculate_indicators(df)
                                df_test = logic.generate_signals(df_test)
                                
                                # Simuler le backtest
                                capital = initial_capital
                                position = 0
                                in_position = False
                                equity_curve = []
                                trades_count = 0
                                
                                for i in range(len(df_test)):
                                    row = df_test.iloc[i]
                                    current_equity = capital + (position * row['close'] if in_position else 0)
                                    equity_curve.append(current_equity)
                                    
                                    if row['entry_signal'] and not in_position and capital > 0 and not pd.isna(row['adx']):
                                        position = (capital * (1 - commission)) / row['close']
                                        capital = 0
                                        in_position = True
                                        trades_count += 1
                                    
                                    elif row['exit_signal'] and in_position:
                                        capital = position * row['close'] * (1 - commission)
                                        position = 0
                                        in_position = False
                                
                                # Finaliser
                                if in_position:
                                    final_equity = position * df_test.iloc[-1]['close'] * (1 - commission)
                                else:
                                    final_equity = capital
                                
                                # Calculer les métriques
                                equity_series = pd.Series(equity_curve)
                                returns = equity_series.pct_change().dropna()
                                
                                if trades_count > 0:  # Au moins 1 trade
                                    sharpe = calculate_sharpe_ratio(returns)
                                    total_return = (final_equity / initial_capital - 1) * 100
                                    
                                    # Drawdown
                                    cummax = equity_series.cummax()
                                    drawdown = (equity_series - cummax) / cummax * 100
                                    max_dd = drawdown.min()
                                    
                                    result = {
                                        'rsi_length': rsi_len,
                                        'rsi_oversold': rsi_os,
                                        'fast_ma': fast,
                                        'slow_ma': slow,
                                        'adx_trend_strength': adx,
                                        'sharpe_ratio': sharpe,
                                        'total_return': total_return,
                                        'max_drawdown': max_dd,
                                        'trades': trades_count,
                                        'final_equity': final_equity
                                    }
                                    
                                    results_list.append(result)
                                    
                                    # Mettre à jour le meilleur
                                    if sharpe > best_sharpe:
                                        best_sharpe = sharpe
                                        best_params = {
                                            'rsi_length': rsi_len,
                                            'rsi_oversold': rsi_os,
                                            'fast_ma': fast,
                                            'slow_ma': slow,
                                            'adx_trend_strength': adx
                                        }
                                        best_results = result
                            
                            except Exception as e:
                                # Ignorer les erreurs silencieusement
                                pass
        
        print(f"\n✓ Optimisation terminée: {tested} combinaisons testées")
        print(f"✓ Combinaisons valides: {len(results_list)}")
        
        if best_params is None:
            print("\n❌ Aucune combinaison valide trouvée!")
            return None
        
        # Afficher les meilleurs résultats
        print("\n" + "="*70)
        print("🏆 MEILLEURS PARAMÈTRES TROUVÉS")
        print("="*70)
        print(f"\nSharpe Ratio: {best_sharpe:.3f}")
        print(f"Rendement Total: {best_results['total_return']:.2f}%")
        print(f"Drawdown Max: {best_results['max_drawdown']:.2f}%")
        print(f"Nombre de Trades: {best_results['trades']}")
        print(f"\nParamètres optimaux:")
        for param, value in best_params.items():
            print(f"  • {param}: {value}")
        
        # Top 5 des meilleures combinaisons
        results_df = pd.DataFrame(results_list)
        results_df = results_df.sort_values('sharpe_ratio', ascending=False)
        
        print("\n" + "="*70)
        print("📊 TOP 5 DES MEILLEURES COMBINAISONS")
        print("="*70)
        print(results_df.head(5)[['rsi_length', 'rsi_oversold', 'fast_ma', 'slow_ma', 
                                    'adx_trend_strength', 'sharpe_ratio', 'total_return', 
                                    'trades']].to_string(index=False))
        
        # Sauvegarder dans le cache
        optimization_result = {
            'best_params': best_params,
            'best_results': best_results,
            'all_results': results_df,
            'date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        if use_cache:
            cache = load_optimization_cache()
            cache_key = get_cache_key(symbol, start_date, end_date, param_ranges)
            # Convertir DataFrame en dict pour JSON
            cache[cache_key] = {
                'best_params': best_params,
                'best_results': best_results,
                'date': optimization_result['date']
            }
            save_optimization_cache(cache)
            print(f"\n✓ Optimisation sauvegardée dans le cache")
        
        return optimization_result