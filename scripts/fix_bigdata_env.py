import re

# Read actual minimax key from global .env
minimax_key = None
with open(r'C:\Users\Claw\AppData\Local\hermes\.env', 'r') as f:
    for line in f:
        if line.startswith('MINIMAX_API_KEY'):
            _, minimax_key = line.strip().split('=', 1)
            break

bot_token = '8759877452:***'

lines = [
    'TELEGRAM_BOT_TOKEN=8759877452:AAHUNealb7VpX8lqAyNiGOVwmyVCi6pH64s',
    'TELEGRAM_ALLOWED_USERS=8098495225',
    'GATEWAY_ALLOW_ALL_USERS=true',
    'TELEGRAM_HOME_CHANNEL=8098495225',
    'TELEGRAM_HOME_CHANNEL_THREAD_ID=',
    f'MINIMAX_API_KEY={minim...with open(r'C:\Users\Claw\AppData\Local\hermes\profiles\bigdataanalyst\.env', 'w') as f:
    f.write('\n'.join(lines) + '\n')

with open(r'C:\Users\Claw\AppData\Local\hermes\profiles\bigdataanalyst\.env', 'r') as f:
    v = f.read()

print('Token AAHUN:', 'AAHUNealb7VpX8lqAyNiGOVwmyVCi6pH64s' in v)
print('MiniMax key:', 'sk-cp-m44t' in v)
print('Lines:', v.count('\n')+1)
