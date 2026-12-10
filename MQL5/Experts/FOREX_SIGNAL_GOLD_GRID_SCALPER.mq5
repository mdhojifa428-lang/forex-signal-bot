//+------------------------------------------------------------------+
//| FOREX SIGNAL BOT GOLD GRID SCALPER                                           |
//| Sequential two-sided breakout grid for MetaTrader 5 (MQL5)      |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"
#property description "Forex Signal Bot Gold Grid Scalper - sequential Buy Stop / Sell Stop EA"

#include <Trade/Trade.mqh>

input string InpTradeSymbol          = "";       // Empty = chart symbol (attach to XAUUSD)
input double InpFixedLot             = 0.01;     // Fixed lot size
input int    InpGridStepPoints       = 10;       // Pending order distance, broker points
input int    InpTakeProfitPoints     = 10;       // TP distance, broker points
input int    InpStopLossPoints       = 5;        // SL distance, broker points
input int    InpMaxCompletedTrades   = 150;      // Stop after this many completed trades
input int    InpMaxSpreadPoints      = 0;        // 0 = disabled
input ulong  InpMagicNumber          = 15121001; // Unique EA identifier
input int    InpDeviationPoints      = 20;       // Maximum execution deviation
input bool   InpResetStatsOnInit     = false;    // Reset saved campaign counters on attach
input bool   InpShowDashboard        = true;     // Show chart dashboard

CTrade trade;
string g_symbol = "", g_key = "";
string g_panel_name = "FSB_GGS_PANEL", g_text_name = "FSB_GGS_TEXT";
string g_status = "Initializing", g_last_result = "None";
double g_done = 0, g_wins = 0, g_losses = 0, g_breakeven = 0, g_net_profit = 0;
ulong g_last_processed_deal = 0;

//+------------------------------------------------------------------+
int OnInit()
{
   g_symbol = (InpTradeSymbol == "" ? _Symbol : InpTradeSymbol);
   if(!SymbolSelect(g_symbol, true))
   {
      Print("Forex Signal Bot: Cannot select symbol ", g_symbol);
      return INIT_FAILED;
   }
   if(InpFixedLot <= 0 || InpGridStepPoints <= 0 || InpTakeProfitPoints <= 0 ||
      InpStopLossPoints <= 0 || InpMaxCompletedTrades <= 0)
      return INIT_PARAMETERS_INCORRECT;

   g_key = StringFormat("FSB_GGS_%s_%I64d", g_symbol, (long)InpMagicNumber);
   LoadCounters();

   trade.SetExpertMagicNumber(InpMagicNumber);
   trade.SetDeviationInPoints(InpDeviationPoints);
   trade.SetTypeFillingBySymbol(g_symbol);
   trade.SetAsyncMode(false);
   EventSetTimer(1); // Also poll when InpTradeSymbol differs from the chart symbol.

   if(InpShowDashboard) CreateDashboard();
   g_status = "Ready - waiting for grid placement";
   UpdateDashboard();
   Print("Forex Signal Bot Gold Grid Scalper initialized on ", g_symbol,
         ". Distances use broker points; campaign cap = ", InpMaxCompletedTrades);
   return INIT_SUCCEEDED;
}

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
{
   EventKillTimer();
   if(ObjectFind(0, g_panel_name) >= 0) ObjectDelete(0, g_panel_name);
   if(ObjectFind(0, g_text_name) >= 0) ObjectDelete(0, g_text_name);
   ChartRedraw(0);
}

//+------------------------------------------------------------------+
void OnTick()
{
   ProcessCycle();
}

//+------------------------------------------------------------------+
void OnTimer()
{
   ProcessCycle();
}

//+------------------------------------------------------------------+
void ProcessCycle()
{
   if(g_done >= InpMaxCompletedTrades)
   {
      g_status = "Campaign complete - trade limit reached";
      UpdateDashboard();
      return;
   }
   if(HasOurPosition())
   {
      UpdateDashboard();
      return;
   }
   if(CountOurPendingOrders() > 0)
   {
      g_status = "Pending grid active - waiting for entry";
      UpdateDashboard();
      return;
   }

   if(InpMaxSpreadPoints > 0)
   {
      MqlTick tick;
      if(!SymbolInfoTick(g_symbol, tick)) return;
      double point = SymbolInfoDouble(g_symbol, SYMBOL_POINT);
      double spread_points = (tick.ask - tick.bid) / point;
      if(spread_points > InpMaxSpreadPoints)
      {
         g_status = StringFormat("Spread guard: %.1f points", spread_points);
         UpdateDashboard();
         return;
      }
   }
   PlaceNextGrid();
   UpdateDashboard();
}

//+------------------------------------------------------------------+
bool PlaceNextGrid()
{
   MqlTick tick;
   if(!SymbolInfoTick(g_symbol, tick))
   {
      g_status = "Cannot read current market price";
      return false;
   }

   double point = SymbolInfoDouble(g_symbol, SYMBOL_POINT);
   int digits = (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS);
   long stops_level = SymbolInfoInteger(g_symbol, SYMBOL_TRADE_STOPS_LEVEL);
   if(point <= 0)
   {
      g_status = "Invalid symbol point size";
      return false;
   }

   if(InpGridStepPoints < stops_level || InpTakeProfitPoints < stops_level ||
      InpStopLossPoints < stops_level)
   {
      g_status = StringFormat("Broker stop level %d points; review grid/TP/SL",
                              (int)stops_level);
      Print("Forex Signal Bot: ", g_status);
      return false;
   }

   double volume = NormalizeVolume(InpFixedLot);
   if(volume <= 0)
   {
      g_status = "Fixed lot is outside broker volume limits";
      return false;
   }

   double buy_entry  = NormalizeDouble(tick.ask + InpGridStepPoints * point, digits);
   double sell_entry = NormalizeDouble(tick.bid - InpGridStepPoints * point, digits);
   double buy_sl = NormalizeDouble(buy_entry - InpStopLossPoints * point, digits);
   double buy_tp = NormalizeDouble(buy_entry + InpTakeProfitPoints * point, digits);
   double sell_sl = NormalizeDouble(sell_entry + InpStopLossPoints * point, digits);
   double sell_tp = NormalizeDouble(sell_entry - InpTakeProfitPoints * point, digits);

   ResetLastError();
   bool buy_ok = trade.BuyStop(volume, buy_entry, g_symbol, buy_sl, buy_tp,
                               ORDER_TIME_GTC, 0, "FSB Gold Grid BUY");
   if(!TradeRequestAccepted(buy_ok))
   {
      g_status = "Buy Stop rejected: " + trade.ResultRetcodeDescription();
      Print("Forex Signal Bot: ", g_status, " | error=", GetLastError());
      return false;
   }

   ResetLastError();
   bool sell_ok = trade.SellStop(volume, sell_entry, g_symbol, sell_sl, sell_tp,
                                 ORDER_TIME_GTC, 0, "FSB Gold Grid SELL");
   if(!TradeRequestAccepted(sell_ok))
   {
      g_status = "Sell Stop rejected; removing unmatched Buy Stop";
      Print("Forex Signal Bot: ", g_status, " | ", trade.ResultRetcodeDescription());
      DeleteOurPendingOrders();
      return false;
   }

   g_status = "Buy Stop + Sell Stop placed";
   PrintFormat("Forex Signal Bot grid placed | BUY STOP %.*f | SELL STOP %.*f | lot %.2f",
               digits, buy_entry, digits, sell_entry, volume);
   return true;
}

//+------------------------------------------------------------------+
bool TradeRequestAccepted(const bool method_result)
{
   if(!method_result) return false;
   uint code = trade.ResultRetcode();
   return (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_PLACED);
}

//+------------------------------------------------------------------+
double NormalizeVolume(const double requested)
{
   double min_lot = SymbolInfoDouble(g_symbol, SYMBOL_VOLUME_MIN);
   double max_lot = SymbolInfoDouble(g_symbol, SYMBOL_VOLUME_MAX);
   double step = SymbolInfoDouble(g_symbol, SYMBOL_VOLUME_STEP);
   if(step <= 0 || requested < min_lot || requested > max_lot) return 0;

   double rounded = MathRound(requested / step) * step;
   int precision = 2;
   if(step < 0.01) precision = 3;
   if(step < 0.001) precision = 4;
   if(step < 0.0001) precision = 5;
   return NormalizeDouble(rounded, precision);
}

//+------------------------------------------------------------------+
bool HasOurPosition()
{
   for(int i = PositionsTotal() - 1; i >= 0; --i)
   {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != g_symbol) continue;

      // On netting accounts, a manual/foreign position can merge with this EA's
      // position. Block new entries whenever this symbol already has a position.
      ulong position_magic = (ulong)PositionGetInteger(POSITION_MAGIC);
      if(position_magic == InpMagicNumber)
         g_status = "Grid EA trade active - waiting for TP / SL";
      else
         g_status = "Safety hold - another position exists on this symbol";
      return true;
   }
   return false;
}

//+------------------------------------------------------------------+
int CountOurPendingOrders()
{
   int count = 0;
   for(int i = OrdersTotal() - 1; i >= 0; --i)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != g_symbol ||
         (ulong)OrderGetInteger(ORDER_MAGIC) != InpMagicNumber)
         continue;
      ENUM_ORDER_TYPE type = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      if(type == ORDER_TYPE_BUY_STOP || type == ORDER_TYPE_SELL_STOP) count++;
   }
   return count;
}

//+------------------------------------------------------------------+
void DeleteOurPendingOrders()
{
   for(int i = OrdersTotal() - 1; i >= 0; --i)
   {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0) continue;
      if(OrderGetString(ORDER_SYMBOL) != g_symbol ||
         (ulong)OrderGetInteger(ORDER_MAGIC) != InpMagicNumber)
         continue;
      ENUM_ORDER_TYPE type = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
      if(type == ORDER_TYPE_BUY_STOP || type == ORDER_TYPE_SELL_STOP)
      {
         if(!trade.OrderDelete(ticket))
            Print("Forex Signal Bot: Failed to delete pending order #", ticket,
                  " - ", trade.ResultRetcodeDescription());
      }
   }
}

//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans,
                        const MqlTradeRequest &request,
                        const MqlTradeResult &result)
{
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD || trans.deal == 0) return;
   if(!HistoryDealSelect(trans.deal)) return;
   if(HistoryDealGetString(trans.deal, DEAL_SYMBOL) != g_symbol ||
      (ulong)HistoryDealGetInteger(trans.deal, DEAL_MAGIC) != InpMagicNumber)
      return;

   ENUM_DEAL_ENTRY entry = (ENUM_DEAL_ENTRY)HistoryDealGetInteger(trans.deal, DEAL_ENTRY);
   if(entry == DEAL_ENTRY_IN || entry == DEAL_ENTRY_INOUT)
   {
      DeleteOurPendingOrders();
      g_status = "Entry filled - opposite pending order cancelled";
      UpdateDashboard();
      return;
   }

   if(entry != DEAL_ENTRY_OUT && entry != DEAL_ENTRY_OUT_BY) return;
   if(trans.deal == g_last_processed_deal) return;

   ulong position_id = (ulong)HistoryDealGetInteger(trans.deal, DEAL_POSITION_ID);
   // Do not count a partial close as a completed trade. Count once the position is flat.
   if(PositionSelect(g_symbol) &&
      (ulong)PositionGetInteger(POSITION_IDENTIFIER) == position_id)
   {
      g_status = "Partial close recorded - remaining position is active";
      UpdateDashboard();
      return;
   }

   g_last_processed_deal = trans.deal;
   double net = CalculatePositionNet(position_id, trans.deal);
   g_done++;
   g_net_profit += net;
   if(net > 0.0000001)
   {
      g_wins++;
      g_last_result = StringFormat("WIN +%.2f", net);
   }
   else if(net < -0.0000001)
   {
      g_losses++;
      g_last_result = StringFormat("LOSS %.2f", net);
   }
   else
   {
      g_breakeven++;
      g_last_result = StringFormat("BREAKEVEN %.2f", net);
   }

   SaveCounters();
   DeleteOurPendingOrders();
   g_status = (g_done >= InpMaxCompletedTrades)
              ? "Campaign complete - trade limit reached"
              : "Trade closed - next grid will be placed";
   PrintFormat("Grid EA result %.0f/%d | %s | net %.2f | W %.0f L %.0f BE %.0f",
               g_done, InpMaxCompletedTrades, g_last_result,
               net, g_wins, g_losses, g_breakeven);
   UpdateDashboard();
}

//+------------------------------------------------------------------+
double CalculatePositionNet(const ulong position_id, const ulong closing_deal)
{
   double total = 0;
   if(!HistorySelectByPosition(position_id))
   {
      // Fallback to the closing deal if the broker history is unavailable.
      return HistoryDealGetDouble(closing_deal, DEAL_PROFIT)
           + HistoryDealGetDouble(closing_deal, DEAL_SWAP)
           + HistoryDealGetDouble(closing_deal, DEAL_COMMISSION)
           + HistoryDealGetDouble(closing_deal, DEAL_FEE);
   }

   for(int i = 0; i < HistoryDealsTotal(); ++i)
   {
      ulong deal_ticket = HistoryDealGetTicket(i);
      if(deal_ticket == 0) continue;
      total += HistoryDealGetDouble(deal_ticket, DEAL_PROFIT)
             + HistoryDealGetDouble(deal_ticket, DEAL_SWAP)
             + HistoryDealGetDouble(deal_ticket, DEAL_COMMISSION)
             + HistoryDealGetDouble(deal_ticket, DEAL_FEE);
   }
   return total;
}

//+------------------------------------------------------------------+
void LoadCounters()
{
   if(InpResetStatsOnInit)
   {
      g_done = 0; g_wins = 0; g_losses = 0; g_breakeven = 0; g_net_profit = 0;
      SaveCounters();
      return;
   }
   g_done = ReadGlobal("done");
   g_wins = ReadGlobal("wins");
   g_losses = ReadGlobal("losses");
   g_breakeven = ReadGlobal("be");
   g_net_profit = ReadGlobal("net");
}

//+------------------------------------------------------------------+
double ReadGlobal(const string suffix)
{
   string name = g_key + "_" + suffix;
   if(!GlobalVariableCheck(name))
   {
      GlobalVariableSet(name, 0);
      return 0;
   }
   return GlobalVariableGet(name);
}

//+------------------------------------------------------------------+
void SaveCounters()
{
   GlobalVariableSet(g_key + "_done", g_done);
   GlobalVariableSet(g_key + "_wins", g_wins);
   GlobalVariableSet(g_key + "_losses", g_losses);
   GlobalVariableSet(g_key + "_be", g_breakeven);
   GlobalVariableSet(g_key + "_net", g_net_profit);
   GlobalVariablesFlush();
}

//+------------------------------------------------------------------+
void CreateDashboard()
{
   if(ObjectFind(0, g_panel_name) < 0)
      ObjectCreate(0, g_panel_name, OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, g_panel_name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, g_panel_name, OBJPROP_XDISTANCE, 14);
   ObjectSetInteger(0, g_panel_name, OBJPROP_YDISTANCE, 22);
   ObjectSetInteger(0, g_panel_name, OBJPROP_XSIZE, 360);
   ObjectSetInteger(0, g_panel_name, OBJPROP_YSIZE, 222);
   ObjectSetInteger(0, g_panel_name, OBJPROP_BGCOLOR, C'14,22,38');
   ObjectSetInteger(0, g_panel_name, OBJPROP_COLOR, C'35,65,88');
   ObjectSetInteger(0, g_panel_name, OBJPROP_BORDER_TYPE, BORDER_FLAT);
   ObjectSetInteger(0, g_panel_name, OBJPROP_BACK, false);
   ObjectSetInteger(0, g_panel_name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, g_panel_name, OBJPROP_HIDDEN, true);

   if(ObjectFind(0, g_text_name) < 0)
      ObjectCreate(0, g_text_name, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, g_text_name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, g_text_name, OBJPROP_XDISTANCE, 27);
   ObjectSetInteger(0, g_text_name, OBJPROP_YDISTANCE, 32);
   ObjectSetInteger(0, g_text_name, OBJPROP_COLOR, C'220,235,246');
   ObjectSetInteger(0, g_text_name, OBJPROP_FONTSIZE, 10);
   ObjectSetString(0, g_text_name, OBJPROP_FONT, "Consolas");
   ObjectSetInteger(0, g_text_name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, g_text_name, OBJPROP_HIDDEN, true);
}

//+------------------------------------------------------------------+
void UpdateDashboard()
{
   if(!InpShowDashboard) return;
   if(ObjectFind(0, g_text_name) < 0) CreateDashboard();

   double win_rate = (g_done > 0 ? (g_wins / g_done) * 100.0 : 0.0);
   int digits = (int)SymbolInfoInteger(g_symbol, SYMBOL_DIGITS);
   double bid = SymbolInfoDouble(g_symbol, SYMBOL_BID);
   string currency = AccountInfoString(ACCOUNT_CURRENCY);
   string dashboard = StringFormat(
      "FSB  |  GOLD GRID SCALPER\n"
      "----------------------------------\n"
      "SYMBOL       %s\n"
      "BID          %.*f\n"
      "FIXED LOT    %.2f\n"
      "GRID / TP    %d / %d points\n"
      "STOP LOSS    %d points\n"
      "----------------------------------\n"
      "COMPLETED    %.0f / %d\n"
      "WINS         %.0f     LOSSES  %.0f\n"
      "BREAKEVEN    %.0f\n"
      "WIN RATE     %.1f%%\n"
      "NET P/L      %.2f %s\n"
      "LAST RESULT  %s\n"
      "STATUS       %s",
      g_symbol, digits, bid, InpFixedLot,
      InpGridStepPoints, InpTakeProfitPoints, InpStopLossPoints,
      g_done, InpMaxCompletedTrades, g_wins, g_losses, g_breakeven,
      win_rate, g_net_profit, currency, g_last_result, g_status);
   ObjectSetString(0, g_text_name, OBJPROP_TEXT, dashboard);
   ChartRedraw(0);
}
//+------------------------------------------------------------------+
