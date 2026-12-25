"""Busca assíncrona e limitada do clima para o OLED."""
import threading
import time


class VisorClima:
    def __init__(self, clima):
        self.clima = clima
        self.proxima_busca = self.proximo_cartao = self.proximo_alerta = 0.0
        self.busca = self.resultado = self.anterior = self.chuva = self.mudanca = None
        self.toque_clima = False

    def _buscar(self):
        self.resultado = self.clima.clima()

    def atualizar(self, agora):
        if agora >= self.proxima_busca and (self.busca is None or not self.busca.is_alive()):
            self.proxima_busca = agora + 900
            self.busca = threading.Thread(target=self._buscar, name="PrevisaoBage", daemon=True)
            self.busca.start()

    def _atual(self):
        dado = self.resultado
        return dado if dado and 0 <= time.time() - dado.atualizado_em < 2700 else None

    def texto(self):
        dado = self._atual()
        return None if dado is None else f"Bagé {round(dado.temperatura_c)}°C"

    def cartao_gesto(self, indice):
        """Uma tela por sacudida; dados em cache, nunca HTTP no loop."""
        from cozmo_companion.core.hora import hora_curta
        if indice % 3 == 0:
            return hora_curta()
        dado = self._atual()
        if dado is None:
            return "Sem clima"
        if indice % 3 == 1:
            return f"{round(dado.temperatura_c)}°C"
        codigo = dado.codigo_previsao
        if codigo is not None:
            cond = ("Tormenta" if codigo >= 95 else "Neve" if codigo in (71,73,75,77,85,86) else "Chuva" if codigo >= 51 else
                    "Nevoeiro" if codigo >= 45 else "Nuvens" if codigo >= 1 else "Claro")
            return f"{cond} {dado.chuva_3h}%" if dado.chuva_3h is not None else cond
        return f"Chuva 3h {dado.chuva_3h}%" if dado.chuva_3h is not None else "Sem previsão"

    def toque(self):
        self.toque_clima = not self.toque_clima
        return None if self.toque_clima else self.texto()

    def aviso(self, agora):
        dado = self._atual()
        if dado is None:
            self.mudanca = None
            return None
        if dado is not self.anterior:
            self.anterior = dado
            p = dado.chuva_3h
            if p is not None and (p >= 60 or p <= 35):
                chuva = p >= 60
                if self.chuva is not None and chuva != self.chuva:
                    self.mudanca = f"Chuva 3h: {p}%" if chuva else "Chuva diminuiu"
                self.chuva = chuva
        if self.mudanca and agora >= self.proximo_alerta:
            return self.mudanca
        return self.texto() if agora >= self.proximo_cartao else None

    def exibido(self, agora, texto):
        self.proximo_cartao = agora + 3600
        if texto == self.mudanca:
            self.mudanca = None
            self.proximo_alerta = agora + 1800
