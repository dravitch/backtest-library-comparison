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


def run_backtesting_library(df):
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
    
    bt = Backtest(
        df_bt, 
        NoNameStrategy,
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
        'stats': stats,
        'bt': bt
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
    
    # Période de test (5 ans)
    end_date = datetime.now()
    start_date = end_date - timedelta(days=5*365)
    
    try:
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
        
        print("\n" + "="*70)
        print("EXÉCUTION DES BACKTESTS")
        print("="*70)
        
        # Méthode 1: Manuel
        print("\n1. Backtesting Manuel avec TA-Lib...")
        manual_bt = ManualBacktest(initial_capital=1000, commission=0.0002)
        manual_results = manual_bt.run(df)
        print(f"   ✓ Rendement: {manual_results['total_return']:.2f}%")
        print(f"   ✓ Drawdown Max: {manual_results['max_drawdown']:.2f}%")
        print(f"   ✓ Trades: {manual_results['total_trades']} (Win: {manual_results['winning_trades']}, Loss: {manual_results['losing_trades']})")
        
        # Méthode 2: Library
        print("\n2. Backtesting avec Library backtesting.py...")
        library_results = run_backtesting_library(df)
        print(f"   ✓ Rendement: {library_results['total_return']:.2f}%")
        print(f"   ✓ Drawdown Max: {library_results['max_drawdown']:.2f}%")
        print(f"   ✓ Trades: {library_results['total_trades']} (Win: {library_results['winning_trades']}, Loss: {library_results['losing_trades']})")
        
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
        
        print(f"\n📊 Écart de rendement: {return_diff:.2f} points de pourcentage")
        print(f"📊 Écart de trades: {trades_diff} trades")
        print(f"📊 Écart capital final: ${abs(library_results['final_equity'] - manual_results['final_equity']):.2f}")
        
        if return_diff < 5 and trades_diff <= 2:
            print("\n✅ CONCLUSION: Les méthodes sont TRÈS COHÉRENTES")
            print("   → Les deux implémentations produisent des résultats similaires")
            print("   → Vous pouvez utiliser l'une ou l'autre avec confiance")
        elif return_diff < 15 or trades_diff <= 5:
            print("\n⚠️  CONCLUSION: DIFFÉRENCES MODÉRÉES détectées")
            print("   → Écarts probablement dus aux différences d'exécution")
            print("   → Recommandation: privilégier la méthode Library (plus testée)")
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
