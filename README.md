# 📦 Tracking Bot

Bot para Telegram que rastreia encomendas de múltiplas plataformas com notificações automáticas.

## Transportadoras Suportadas

- 🇧🇷 Correios
- 🛒 Amazon
- 🌏 AliExpress
- 🛍 Shopee
- 📦 DHL, FedEx, UPS
- ➕ Mais de 2000 outras via 17track

## Requisitos

- Python 3.10+
- Conta no [BotFather](https://t.me/BotFather) (Telegram)
- Conta na [17track API](https://api.17track.net)
- Conta no [SeuRastreio](https://seurastreio.com.br)

## Instalação

```bash
git clone https://github.com/seu-usuario/tracking_bot.git
cd tracking_bot
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/macOS
source venv/bin/activate

pip install -r requirements.txt
```

## Configuração

Crie um arquivo `.env` na raiz do projeto:

```env
# OBRIGATÓRIO: Token do BotFather (https://t.me/BotFather)
TELEGRAM_TOKEN=SEU_TOKEN_AQUI

# OBRIGATÓRIO: Chave da API 17track (https://api.17track.net)
TRACK17_API_KEY=SUA_CHAVE_17TRACK_AQUI

# OBRIGATÓRIO: Chave da API SeuRastreio (https://seurastreio.com.br)
SEURASTREIO_API_KEY=sr_live_sua_chave_aqui

# Intervalo de verificação automática em minutos (padrão: 30)
CHECK_INTERVAL_MINUTES=30

# Caminho do banco de dados SQLite
DB_PATH=tracking.db
```

### Obtendo as chaves

**Telegram:**
1. Abra o [@BotFather](https://t.me/BotFather) no Telegram
2. Envie `/newbot` e siga as instruções
3. Copie o token gerado para `TELEGRAM_TOKEN`

**17track:**
1. Cadastre-se em [api.17track.net](https://api.17track.net)
2. Acesse **Settings → Security → Access Key**
3. Copie a chave para `TRACK17_API_KEY`

**SeuRastreio:**
1. Cadastre-se em [seurastreio.com.br](https://seurastreio.com.br)
2. Acesse **Dashboard → Chaves de API**
3. Gere uma chave gratuita e copie para `SEURASTREIO_API_KEY`

## Uso

```bash
python bot.py
```

O banco de dados `tracking.db` é criado automaticamente na primeira execução.

## Comandos

| Comando | Descrição |
|---|---|
| `/start` | Boas-vindas e introdução |
| `/help` | Lista todos os comandos |
| `/status` | Verifica se as APIs estão funcionando |
| `/rastrear CÓDIGO` | Rastreia e salva uma encomenda |
| `/rastrear CÓDIGO Nome` | Salva com apelido personalizado |
| `/minhas` | Lista suas encomendas salvas |
| `/remover CÓDIGO` | Remove uma encomenda |
| `/limpar` | Remove todas as encomendas |

Você também pode enviar o código diretamente na conversa sem usar nenhum comando.
