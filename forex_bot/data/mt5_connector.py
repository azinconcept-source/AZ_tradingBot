import MetaTrader5 as mt5

class MT5Connector:
    def connect(self):
        if not mt5.initialize():
            print(f"MT5 init failed: {mt5.last_error()}")
            return False
        info = mt5.account_info()
        print(f"Connected: Account {info.login} | Broker: {info.company}")
        return True

    def disconnect(self):
        mt5.shutdown()

    def is_connected(self):
        return mt5.terminal_info() is not None
