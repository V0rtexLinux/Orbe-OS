import datetime
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def register(ctx):
    def hora_data(**_):
        n = datetime.datetime.now()
        return f"{DIAS[n.weekday()]}, {n.day} de {MESES[n.month - 1]} de {n.year}, {n:%H:%M}"
    return [{"name": "hora_data", "description": "Hora e data atuais.", "run": hora_data}]
