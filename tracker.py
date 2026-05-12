import re
import httpx
import logging
from typing import Optional
from config import Config

logger = logging.getLogger(__name__)

# Mapeamento de status 17track
STATUS_MAP = {
    0:  "pending",
    10: "pending",
    20: "in_transit",
    30: "in_transit",
    35: "out_for_delivery",
    40: "delivered",
    50: "exception",
    60: "exception",
}

STATUS_EMOJI = {
    "pending":          "⏳",
    "in_transit":       "🚚",
    "out_for_delivery": "🛵",
    "delivered":        "✅",
    "exception":        "⚠️",
    "unknown":          "❓",
}


class TrackingService:
    def __init__(self, config: Config):
        self.config = config
        self.client = httpx.AsyncClient(timeout=30)

    async def track(self, code: str, carrier: Optional[str] = None) -> Optional[dict]:
        code = code.upper().strip()
        detected = carrier or self._detect_carrier(code)

        result = None

        # Tenta 17track primeiro (cobre a maioria)
        if self.config.track17_api_key:
            result = await self._track_17track(code, detected)

        # Fallback: Correios via scraping público
        if not result and self._is_correios_code(code):
            result = await self._track_correios(code)

        return result

    # Detecção de transportadora

    def _detect_carrier(self, code: str) -> Optional[str]:
        patterns = {
            r"^[A-Z]{2}\d{9}BR$": "correios",
            r"^TBA\d{12}$": "amazon",
            r"^\d{13}$": "aliexpress",
            r"^SP\d{14}$": "shopee",
            r"^\d{10,11}$": "shopee",
            r"^1Z[A-Z0-9]{16}$": "ups",
            r"^\d{12}$": "fedex",
            r"^\d{15}$": "fedex",
            r"^[0-9]{10}[0-9]{0,2}$": "dhl",
            r"^JD\d{18}$": "jdl",
        }
        for pattern, carrier in patterns.items():
            if re.match(pattern, code):
                return carrier
        return None

    def _is_correios_code(self, code: str) -> bool:
        return bool(re.match(r"^[A-Z]{2}\d{9}BR$", code))

    # 17track API

    async def _track_17track(self, code: str, carrier: Optional[str]) -> Optional[dict]:
        headers = {
            "17token": self.config.track17_api_key,
            "Content-Type": "application/json",
        }

        # Registra o código para rastreamento (necessário antes de consultar)
        register_payload = [{"number": code}]
        if carrier:
            register_payload[0]["carrier"] = self._carrier_to_17track(carrier)

        try:
            await self.client.post(
                "https://api.17track.net/track/v2.2/register",
                json=register_payload,
                headers=headers,
            )

            # Consulta o rastreamento
            resp = await self.client.post(
                "https://api.17track.net/track/v2.2/gettracklist",
                json=[{"number": code}],
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()

            accepted = data.get("data", {}).get("accepted", [])
            if not accepted:
                return None

            track_info = accepted[0].get("track", {})
            events_raw = track_info.get("tracking", {}).get("providers", [])

            events = []
            for provider in events_raw:
                for ev in provider.get("events", []):
                    events.append({
                        "date":        ev.get("time_iso", ev.get("time_utc", "")),
                        "description": ev.get("description", ""),
                        "location":    ev.get("location", ""),
                    })

            # Ordena por data (mais recente primeiro)
            events.sort(key=lambda x: x["date"], reverse=True)

            raw_status = track_info.get("tag", 0)
            status = STATUS_MAP.get(raw_status, "unknown")

            # Nome da transportadora detectada
            carrier_name = (
                accepted[0].get("carrier", {}).get("name", "")
                or carrier
                or "Detectando..."
            )

            return {
                "code":    code,
                "carrier": carrier_name,
                "status":  status,
                "events":  events,
            }

        except httpx.HTTPStatusError as e:
            logger.error(f"17track HTTP error para {code}: {e}")
        except Exception as e:
            logger.error(f"17track erro inesperado para {code}: {e}")

        return None

    def _carrier_to_17track(self, carrier: str) -> Optional[int]:
        # Converte nome de transportadora para o código numérico da 17track
        mapping = {
            "correios":  100002,
            "amazon":    100143,
            "aliexpress": 100209,
            "shopee":    190672,
            "dhl":       100002469,
            "fedex":     100003,
            "ups":       100007,
        }
        return mapping.get(carrier.lower())

    # Correios (scraping público)

    async def _track_correios(self, code: str) -> Optional[dict]:
        try:
            resp = await self.client.get(
                f"https://proxyapp.correios.com.br/v1/sro-rastro/{code}",
                headers={
                    "User-Agent": "CorreiosApp/7.0",
                    "Accept": "application/json",
                },
            )
            resp.raise_for_status()
            data = resp.json()

            objetos = data.get("objetos", [])
            if not objetos:
                return None

            obj = objetos[0]
            eventos_raw = obj.get("eventos", [])

            events = []
            for ev in eventos_raw:
                desc = ev.get("descricao", "")
                detalhe = ev.get("detalhe", "")
                if detalhe:
                    desc = f"{desc} — {detalhe}"

                unidade = ev.get("unidade", {})
                local = ""
                if unidade:
                    end = unidade.get("endereco", {})
                    cidade = end.get("cidade", "")
                    uf = end.get("uf", "")
                    if cidade:
                        local = f"{cidade}/{uf}" if uf else cidade

                events.append({
                    "date":        ev.get("dtHrCriado", ""),
                    "description": desc,
                    "location":    local,
                })

            # Verifica se foi entregue
            status = "in_transit"
            if events:
                last_desc = events[0]["description"].lower()
                if "entregue" in last_desc or "objeto entregue" in last_desc:
                    status = "delivered"
                elif "saiu para entrega" in last_desc:
                    status = "out_for_delivery"

            return {
                "code":    code,
                "carrier": "Correios",
                "status":  status,
                "events":  events,
            }

        except httpx.HTTPStatusError as e:
            logger.error(f"Correios HTTP error para {code}: {e.response.status_code}")
        except Exception as e:
            logger.error(f"Correios erro inesperado para {code}: {e}")

        return None

    # Formatação

    @staticmethod
    def format_result(result: dict, name: Optional[str] = None) -> str:
        """Formata o resultado do rastreamento para envio no Telegram."""
        code    = result["code"]
        carrier = result.get("carrier", "Desconhecida")
        status  = result.get("status", "unknown")
        events  = result.get("events", [])

        emoji = STATUS_EMOJI.get(status, "❓")
        label = {
            "pending":          "Aguardando postagem",
            "in_transit":       "Em trânsito",
            "out_for_delivery": "Saiu para entrega",
            "delivered":        "Entregue ✅",
            "exception":        "Atenção / Problema",
            "unknown":          "Desconhecido",
        }.get(status, status)

        title = name or code
        lines = [
            f"📦 *{title}*",
            f"🔖 Código: `{code}`",
            f"🚛 Transportadora: {carrier}",
            f"{emoji} Status: *{label}*",
            "",
        ]

        if events:
            lines.append("📋 *Últimas atualizações:*")
            for ev in events[:5]:  # Máximo 5 eventos
                date     = ev.get("date", "")[:16].replace("T", " ")
                desc     = ev.get("description", "")
                location = ev.get("location", "")

                line = f"• *{desc}*"
                if location:
                    line += f"\n  📍 {location}"
                if date:
                    line += f"\n  🕐 {date}"
                lines.append(line)
        else:
            lines.append("_Nenhum evento encontrado ainda._")

        return "\n".join(lines)

    async def close(self):
        await self.client.aclose()