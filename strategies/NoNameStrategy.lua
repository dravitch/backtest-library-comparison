//@version=5
strategy("NONAME Strategy", overlay=true, pyramiding=1, commission_type=strategy.commission.percent, commission_value=0.02, initial_capital=1000, default_qty_type = strategy.percent_of_equity, default_qty_value = 100) 
//v219 - without end_cross - 30 min optimal - Profit 341% - DD=27% - BRETT

// Inputs
rsi_length = input(14)
rsi_oversold = input(20) 
fast_ma = input(23)
slow_ma = input(123)
ADX_trend_strength = 20 // Réduit pour permettre plus de trades
RSI_force_sell = 80 // Augmenté pour permettre plus de trades


// Variables
var float rsi = na
var bool isLongEntered = false // Renommé "isLongEntered" pour plus de clarté
var bool bearish_cross = false
var bool bullish_cross = false
var bool end_cross = false

// Calculate indicators
rsi := ta.rsi(close, rsi_length)
fast_sma = ta.sma(close, fast_ma) 
slow_sma = ta.sma(close, slow_ma)
fast_ema = ta.ema(close, fast_ma) 
slow_ema = ta.ema(close, slow_ma)
fast_ema_slope = fast_ema - fast_ema[1]
linreg_value = ta.linreg(fast_ema, 14, 0)
[diPlus, diMinus, adx] = ta.dmi(14, 14)

bullish_cross := ta.crossover(fast_sma, slow_sma) and adx > ADX_trend_strength 
bearish_cross := ta.crossunder(fast_sma, slow_sma) and adx < ADX_trend_strength
end_cross := ta.crossover(fast_sma, close)

// Trading strategy
if (strategy.equity > 0)
  //  if (bullish_cross and fast_ema_slope > 0) or rsi < rsi_oversold
    if rsi < rsi_oversold or (bullish_cross and fast_ema_slope > 0)
        strategy.entry("long", strategy.long)
        isLongEntered := true  // Marquer l'entrée en position longue

    if (isLongEntered and bearish_cross) //or end_cross//or (rsi > RSI_force_sell and fast_ema_slope > 0)
        strategy.close("long")
        isLongEntered := false // Marquer la sortie de position longue


//plot(fast_ema_slope, title="Fast EMA Slope",  color=color.yellow, linewidth=2)
plot(linreg_value, title="LinReg Value", color=color.yellow, linewidth=2)// Plot the slope of the fast EMA

// Affichage des indicateurs principaux
//plot(rsiVal, title="RSI (14)", color=color.green, linewidth=1)
plot(fast_ema, title="EMA (fastema)", color=color.blue, linewidth=2)
plot(slow_ema, title="EMA (slowema)", color=color.fuchsia, linewidth=2)
//plot(linreg_value, title="LinReg Value", color=color.yellow, linewidth=2)// Plot the slope of the fast EMA

// Affichage des zones d'entrée et de sortie
//plotshape(buyZone, title="Buy Zone", style=shape.triangleup, color=color.green, location=location.top)
//plotshape(sellZone, title="Sell Zone", style=shape.triangledown, color=color.red, location=location.top)

// Affichage des points de croisement
plotshape(bullish_cross, title="Croisement haussier", style=shape.triangleup, color=color.green, location=location.abovebar)
plotshape(bearish_cross, title="Croisement baissier", style=shape.triangledown, color=color.red, location=location.belowbar)

// Coloration des zones entre les croisements
bgcolor(bullish_cross ? color.new(color.green, 50) : na)
bgcolor(bearish_cross ? color.new(color.red, 50) : na)

//Création d'une série pour les croisements
crossSeries = float(na)
crossSeries := bullish_cross ? 1 : bearish_cross ? -1 : nz(crossSeries[1])

// Coloration des zones entre les croisements
bgcolor(crossSeries == 1 ? color.new(color.green, 90) : crossSeries == -1 ? color.new(color.red, 90) : na)

