import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SYMBOL                = os.getenv('SYMBOL', 'EURUSDm')
    TIMEFRAME             = os.getenv('TIMEFRAME', 'H1')
    CANDLES_HISTORY       = int(os.getenv('CANDLES_HISTORY', 1000))
    POLL_INTERVAL_SECONDS = int(os.getenv('POLL_INTERVAL_SECONDS', 60))
    DB_PATH               = os.getenv('DB_PATH', 'forex_bot.db')

    # Risk management
    RISK_PCT              = float(os.getenv('RISK_PCT', '0.01'))
    MAX_DAILY_LOSS_PCT    = float(os.getenv('MAX_DAILY_LOSS_PCT', '0.03'))
    MAX_OPEN_TRADES       = int(os.getenv('MAX_OPEN_TRADES', '3'))
    MAX_PER_CORR_GROUP    = int(os.getenv('MAX_PER_CORR_GROUP', '2'))
    KILL_SWITCH_DD_PCT    = float(os.getenv('KILL_SWITCH_DD_PCT', '0.10'))
    ATR_SL_MULT           = float(os.getenv('ATR_SL_MULT', '1.5'))
    RR_TP1                = float(os.getenv('RR_TP1', '1.5'))
    RR_TP2                = float(os.getenv('RR_TP2', '3.0'))
    MAGIC_NUMBER          = int(os.getenv('MAGIC_NUMBER', '20250101'))

    # Strategy Params
    MIN_WICK_RATIO         = float(os.getenv('MIN_WICK_RATIO', '0.5'))
    MIN_SIGNAL_STRENGTH    = int(os.getenv('MIN_SIGNAL_STRENGTH', '3'))
    MIN_SIGNAL_STRENGTH_OB = 3

    # ── Prompt 2: Multi-Timeframe Filter ────────────────────────────────────
    MTF_FILTER_ENABLED    = os.getenv('MTF_FILTER_ENABLED', 'True').lower() == 'true'
    MTF_TIMEFRAME         = os.getenv('MTF_TIMEFRAME', 'D1')   # Bias TF (Layer 1)
    # Execution TFs (Layer 2/3): M15 and M5 confirm entry-level momentum
    # Set MTF_EXEC_TIMEFRAMES='' in .env to disable execution TF checks
    MTF_EXEC_TIMEFRAMES   = [tf.strip() for tf in
                              os.getenv('MTF_EXEC_TIMEFRAMES', 'M15,M5').split(',')
                              if tf.strip()]
    # False = at least one exec TF must align (relaxed)
    # True  = ALL exec TFs must align (strict)
    MTF_REQUIRE_ALL_EXEC  = os.getenv('MTF_REQUIRE_ALL_EXEC', 'False').lower() == 'true'

    # ── Prompt 4: News Filter ────────────────────────────────────────────────
    NEWS_FILTER_ENABLED   = os.getenv('NEWS_FILTER_ENABLED', 'True').lower() == 'true'
    NEWS_BLOCK_MINUTES    = int(os.getenv('NEWS_BLOCK_MINUTES', '30'))

    # ── Prompt 6: RSI Filter ─────────────────────────────────────────────────
    RSI_SHORT_THRESHOLD   = float(os.getenv('RSI_SHORT_THRESHOLD', '60'))
    RSI_LONG_THRESHOLD    = float(os.getenv('RSI_LONG_THRESHOLD', '40'))

    # ── Prompt 8: BOS Strength Filter ───────────────────────────────────────
    BOS_STRENGTH_MULT     = float(os.getenv('BOS_STRENGTH_MULT', '0.8'))

    # ── Prompt 9: Volatility Filter ──────────────────────────────────────────
    MIN_ATR_THRESHOLD     = float(os.getenv('MIN_ATR_THRESHOLD', '0.0003'))

    # ── Prompt 14: Body-Based Order Blocks ──────────────────────────────────
    OB_USE_BODY           = os.getenv('OB_USE_BODY', 'True').lower() == 'true'

    # ── Prompt 18: AI Signal Scoring (optional) ─────────────────────────────
    AI_SCORING_ENABLED    = os.getenv('AI_SCORING_ENABLED', 'False').lower() == 'true'
    AI_SCORE_THRESHOLD    = float(os.getenv('AI_SCORE_THRESHOLD', '0.7'))

    # Telegram
    TELEGRAM_TOKEN        = os.getenv('TELEGRAM_TOKEN', '8547121735:AAGOWtllrHKHaw_Doj2P4rXQizPEn7yEGZ4')
    TELEGRAM_CHAT_ID      = os.getenv('TELEGRAM_CHAT_ID', '6034291580')

config = Config()
