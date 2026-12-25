# Comportamento e sensores
## Dois modos
- **Base**: escolha inicial segura. Somente o botão superior arma o modo livre. Levantar, sacudir, perda de contato ou leitura falsa nunca desbloqueiam motores. A base física continua protegida mesmo se o modo livre estiver armado.
- **Livre**: depois do botão e fora da base, com RX, bateria, orientação, chão e câmera válidos. Passeios curtos, baixos limites de velocidade e pausas. Ao pegar, inclinar, perder leitura ou detectar precipício, para. Não faz ré cega. Sacudida usa grupos originais DizzyReaction/CodeLabDizzy; proteção de rodas e lift continua valendo mesmo durante animações.
## Percepção
- RobotState: velocidade real das duas rodas, ângulo de cabeça, aceleração, giroscópio, orientação e bateria; o sono segue a escolha lógica BASE, rodas realmente paradas e orientação/pickup. Perda elétrica momentânea não desperta o Cozmo; nunca autoriza motores.
- Cozmo original tem um sensor físico inferior (o protocolo reserva quatro campos). Neste HW, canal 0 é o ativo; zero nele ou leitura antiga bloqueia andar. Outros modelos podem configurar canais reais. Stop-on-cliff do firmware permanece ativo no modo livre.
- O acelerômetro registra carinho. A sacudida exige mudanças alternadas de direção no IMU, sem confundir comandos próprios: ao pegar no modo base, sacudir suavemente alterna hora → temperatura → previsão (próximas três horas) → hora. Um cartão por gesto. Sem HTTP bloqueante; previsão em cache, sem inventar dados quando indisponível. Botão usa ButtonPressed; o campo bruto de toque do backpack é só diagnóstico, não evidência de sensor capacitivo funcional.
- Câmera: imagens locais, não gravadas, fila curta e descarte de frames velhos. Na base, janelas curtas de 4–6 s, intervalos 3–5 min, apenas de dia e com RX verde. Qualquer condição de carga/frágil, jogo, sono ou levantamento encerra a observação. HSV/cascata/sensores são best-effort, não um sistema anticolisão certificado. Livre somente sob supervisão em superfície ampla, plana e longe de bordas.
- À noite (22h–7h), cochila 5–12 min, olhos fechados/ronco baixo, desperta naturalmente ou por interação. Sem iluminação aleatória enquanto dorme e sem streaming de câmera na base. Cabeça relaxa a -12°, retorna a ~18°; watchdog não interrompe cabeça por flag de roda falsa.
- Reconexão reassocia câmera e sensores de chão ao cliente novo; não deixa callbacks presos na sessão antiga.
## Referências
- [PyCozmo: sensores e funções do firmware](https://github.com/zayfod/pycozmo/blob/master/docs/functions.md)
- [Open-Meteo: weather_code e precipitation_probability](https://open-meteo.com/en/docs)
