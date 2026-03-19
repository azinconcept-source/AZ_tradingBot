import MetaTrader5 as mt5

if not mt5.initialize():
    print("MT5 initialize failed")
    quit()

print("MetaTrader5 version:", mt5.version())

# List all constants with FILLING in their name
filling_constants = [x for x in dir(mt5) if 'FILLING' in x]
print("Filling constants:", filling_constants)

symbols = ['EURUSDm', 'GBPUSDm', 'USDJPYm', 'XAUUSDm']
for sym in symbols:
    info = mt5.symbol_info(sym)
    if info:
        print(f"{sym} filling_mode: {info.filling_mode}")
    else:
        print(f"{sym} not found")

mt5.shutdown()
