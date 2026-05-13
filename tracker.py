import re
import httpx
import logging
from typing import Optional
from config import Config

logger = logging.getLogger(__name__)

STATUS_MAP_17TRACK = {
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

# Mensagens de erro amigáveis por tipo
ERROR_MESSAGES = {
    "api_unavailable": (
        "⚠️ O serviço de rastreamento está temporariamente indisponível.\n"
        "Tente novamente em alguns minutos."
    ),
    "not_found": (
        "🔍 Código não encontrado no sistema.\n\n"
        "Possíveis motivos:\n"
        "• Objeto recém-postado (aguarde 2-6h)\n"
        "• Código digitado incorretamente\n"
        "• Transportadora ainda não registrou o objeto"
    ),
    "invalid_key": (
        "🔑 Chave de API inválida ou expirada.\n"
        "Verifique as configurações do bot."
    ),
    "timeout": (
        "⏱ O serviço demorou muito para responder.\n"
        "Tente novamente em instantes."
    ),
    "unknown": (
        "❌ Erro inesperado ao rastrear.\n"
        "Tente novamente mais tarde."
    ),
}


class TrackingService:
    def __init__(self, config: Config):
        self.config = config
        self.client = httpx.AsyncClient(timeout=30)

    async def track(self, code: str, carrier: Optional[str] = None) -> dict:
        code     = code.upper().strip()
        detected = carrier or self._detect_carrier(code)
        result   = None

        # Correios
        if self._is_correios_code(code):
            if self.config.seurastreio_api_key:
                result = await self._track_seurastreio(code)
            else:
                return self._error_result(code, "invalid_key", "Correios")

        # Demais → 17track
        if not result and self.config.track17_api_key:
            result = await self._track_17track(code, detected)
        elif not result and not self.config.track17_api_key:
            return self._error_result(code, "invalid_key")

        if not result:
            return self._error_result(code, "not_found", detected)

        return result

    async def check_apis(self) -> dict:
        # Verifica se as APIs estão respondendo. Usado pelo /status
        status = {}

        # Verifica SeuRastreio
        if self.config.seurastreio_api_key:
            try:
                resp = await self.client.get(
                    "https://seurastreio.com.br/api/public/rastreio/AA000000000BR",
                    headers={"Authorization": f"Bearer {self.config.seurastreio_api_key}"},
                )
                # 401 = chave inválida, 404 = API ok mas código não existe (esperado)
                status["seurastreio"] = "ok" if resp.status_code in (200, 404, 422) else "error"
            except httpx.TimeoutException:
                status["seurastreio"] = "timeout"
            except Exception:
                status["seurastreio"] = "error"
        else:
            status["seurastreio"] = "not_configured"

        # Verifica 17track
        if self.config.track17_api_key:
            try:
                resp = await self.client.post(
                    "https://api.17track.net/track/v2.2/gettracklist",
                    json=[{"number": "TEST000000000"}],
                    headers={"17token": self.config.track17_api_key, "Content-Type": "application/json"},
                )
                status["17track"] = "ok" if resp.status_code == 200 else "error"
            except httpx.TimeoutException:
                status["17track"] = "timeout"
            except Exception:
                status["17track"] = "error"
        else:
            status["17track"] = "not_configured"

        return status

    # Helpers

    def _error_result(self, code: str, error_type: str, carrier: Optional[str] = None) -> dict:
        return {
            "code":    code,
            "carrier": carrier or "Desconhecida",
            "status":  "unknown",
            "events":  [],
            "error":   error_type,
        }

    def _detect_carrier(self, code: str) -> Optional[str]:
        patterns = {
            r"^[A-Z]{2}\d{9}BR$": "correios",
            r"^TBA\d{12}$":        "amazon",
            r"^\d{13}$":           "aliexpress",
            r"^SP\d{14}$":         "shopee",
            r"^\d{10,11}$":        "shopee",
            r"^1Z[A-Z0-9]{16}$":   "ups",
            r"^\d{12}$":           "fedex",
            r"^\d{15}$":           "fedex",
            r"^[0-9]{10,12}$":     "dhl",
            r"^JD\d{18}$":         "jdl",
        }
        for pattern, c in patterns.items():
            if re.match(pattern, code):
                return c
        return None

    def _is_correios_code(self, code: str) -> bool:
        return bool(re.match(r"^[A-Z]{2}\d{9}BR$", code))

    # SeuRastreio

    async def _track_seurastreio(self, code: str) -> Optional[dict]:
        try:
            resp = await self.client.get(
                f"https://seurastreio.com.br/api/public/rastreio/{code}",
                headers={
                    "Authorization": f"Bearer {self.config.seurastreio_api_key}",
                    "Content-Type": "application/json",
                },
            )

            if resp.status_code == 401:
                logger.error("SeuRastreio: chave inválida")
                return self._error_result(code, "invalid_key", "Correios")

            if resp.status_code == 404:
                return self._error_result(code, "not_found", "Correios")

            resp.raise_for_status()
            data = resp.json()

            evento_recente = data.get("eventoMaisRecente", {})
            historico      = data.get("historico", [])

            events = []
            if historico:
                for ev in historico:
                    events.append({
                        "date":        ev.get("data", ""),
                        "description": ev.get("descricao", ""),
                        "location":    ev.get("local", ""),
                    })
            elif evento_recente:
                events.append({
                    "date":        evento_recente.get("data", ""),
                    "description": evento_recente.get("descricao", ""),
                    "location":    evento_recente.get("local", ""),
                })

            if not events:
                return self._error_result(code, "not_found", "Correios")

            status = self._detect_status_correios(events[0]["description"])

            return {"code": code, "carrier": "Correios", "status": status, "events": events, "error": None}

        except httpx.TimeoutException:
            logger.error(f"SeuRastreio timeout para {code}")
            return self._error_result(code, "timeout", "Correios")
        except httpx.HTTPStatusError as e:
            logger.error(f"SeuRastreio HTTP {e.response.status_code} para {code}")
            return self._error_result(code, "api_unavailable", "Correios")
        except Exception as e:
            logger.error(f"SeuRastreio erro inesperado para {code}: {e}")
            return self._error_result(code, "unknown", "Correios")

    def _detect_status_correios(self, descricao: str) -> str:
        desc = descricao.lower()
        if "entregue" in desc:
            return "delivered"
        if "saiu para entrega" in desc or "saída para entrega" in desc:
            return "out_for_delivery"
        if "postado" in desc or "objeto criado" in desc:
            return "pending"
        if "devolvido" in desc or "devolu" in desc:
            return "exception"
        return "in_transit"

    # 17track

    async def _track_17track(self, code: str, carrier: Optional[str]) -> Optional[dict]:
        headers = {
            "17token": self.config.track17_api_key,
            "Content-Type": "application/json",
        }
        register_payload = [{"number": code}]
        if carrier:
            c = self._carrier_to_17track(carrier)
            if c:
                register_payload[0]["carrier"] = c

        try:
            await self.client.post(
                "https://api.17track.net/track/v2.2/register",
                json=register_payload,
                headers=headers,
            )
            resp = await self.client.post(
                "https://api.17track.net/track/v2.2/gettracklist",
                json=[{"number": code}],
                headers=headers,
            )

            if resp.status_code == 401:
                return self._error_result(code, "invalid_key", carrier)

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
            events.sort(key=lambda x: x["date"], reverse=True)

            raw_status   = track_info.get("tag", 0)
            status       = STATUS_MAP_17TRACK.get(raw_status, "unknown")
            carrier_name = accepted[0].get("carrier", {}).get("name", "") or carrier or "Detectando..."

            return {"code": code, "carrier": carrier_name, "status": status, "events": events, "error": None}

        except httpx.TimeoutException:
            logger.error(f"17track timeout para {code}")
            return self._error_result(code, "timeout", carrier)
        except httpx.HTTPStatusError as e:
            logger.error(f"17track HTTP {e.response.status_code} para {code}")
            return self._error_result(code, "api_unavailable", carrier)
        except Exception as e:
            logger.error(f"17track erro inesperado para {code}: {e}")
            return self._error_result(code, "unknown", carrier)

    def _carrier_to_17track(self, carrier: str) -> Optional[int]:
        mapping = {
            "amazon":     100143,
            "aliexpress": 100209,
            "shopee":     190672,
            "dhl":        100002469,
            "fedex":      100003,
            "ups":        100007,
        }
        return mapping.get(carrier.lower())

    # Formatação

    @staticmethod
    def format_result(result: dict, name: Optional[str] = None) -> str:
        """Formata resultado para o Telegram. Trata erros com mensagens amigáveis."""
        error = result.get("error")
        if error:
            return f"❌ *Não foi possível rastrear `{result['code']}`*\n\n{ERROR_MESSAGES.get(error, ERROR_MESSAGES['unknown'])}"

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
            for ev in events[:5]:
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