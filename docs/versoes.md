# Histórico de versões

O [guia completo](guia-completo.md) apresenta o catálogo dos 37 efeitos, compatibilidade por destino, controles, exemplos de uso e limitações da versão atual.

## 24/12/2026 — Configuração protegida e código dividido

- **Configuração danificada:** se o arquivo não puder ser lido, o app guarda uma cópia em `config-danificada.json` antes de criar outro. Antes, as chaves eram perdidas.
- **Arquivo em uso:** quando um antivírus ou backup está lendo a configuração, o app espera um instante e tenta de novo, em vez de perder a mudança. O mesmo vale para a leitura ao abrir: antes, ela podia começar vazia e apagar as chaves.
- **Janela Configuração:** fechá-la logo após uma mudança não deixa mais um temporizador solto, que podia acionar outra tela.
- **Código:** `controle_led.py` foi dividido em módulos por assunto. Os comandos e as telas não mudaram.

**Validação:** os testes automatizados agora abrem o app inteiro com LEDs, Tuya e Windows simulados.

## 24/12/2026 — Controle pelo celular

- **Opções → Controlar pelo celular…** mostra um QR Code. O celular, no mesmo Wi-Fi, abre a tela no navegador, sem instalar nada.
- A tela traz um desenho das peças, destino (Tudo, Fita, Placa-mãe, Memórias, Outros), cor, branco, efeitos, velocidade, brilho e energia. Em **Tudo**, mudar o brilho conserva a cor de cada peça.
- Vem desligado e só aceita quem escaneou o código. **Desconectar todos os celulares** invalida os códigos anteriores.
- Erros aparecem no celular, sem abrir janelas no PC.

**Validação:** testes automatizados do servidor e dos comandos, e a tela usada em um navegador com tamanho de celular, com PC e controlador Tuya simulados. O acesso por um celular de verdade, o aviso do Firewall do Windows e o Tailscale ainda precisam de teste.

## 23/12/2026 — Funciona em outros PCs e controladores

- **Região Tuya:** os sete data centers podem ser escolhidos em **Opções → Configurações**. Configurações antigas continuam em Western America.
- **Controlador Tuya:** o app lê os comandos e as faixas do dispositivo e se adapta a códigos com e sem `_v2`, fitas só RGB e luzes só brancas. Quando o controlador não aceita cor ou efeitos, o app explica o motivo.
- **Hardware do PC:** partes que o PC não tem ficam fora das abas e dos comandos. A falha de um dispositivo não impede mais os outros de mudar.
- **Aba Outros (opcional, desativada por padrão):** placa de vídeo, teclado, mouse, cooler e demais dispositivos do OpenRGB.
- **OpenRGB:** procurado nas pastas de programas do Windows e no PATH, com **Localizar OpenRGB…** para outros locais. Modos com nomes de outras marcas (Custom, Rainbow Wave, Color Cycle) também são reconhecidos.
- **Desligado continua desligado:** o app lembra que a placa-mãe ou os outros dispositivos foram desligados e não os acende ao abrir. Desligar usa o modo Off quando o dispositivo não aceita cor.
- **Falhas passageiras:** um dispositivo com erro deixa de travar a animação dos demais, e uma instabilidade da Tuya não impede mais o app de reconhecer o controlador na tentativa seguinte.
- **Perseguição:** em um dispositivo só, a luz percorre os LEDs dele em vez de piscar o conjunto.
- **Segurança:** Pillow atualizado para a versão 13, e o OpenRGB nunca é aberto a partir da pasta atual.

**Validação:** testes automatizados e uma execução do app com um PC simulado (placa-mãe, placa de vídeo, teclado e controlador Tuya sem `_v2` na Europa). Na fita real, só a leitura de estado e de comandos foi conferida. Outras regiões, outros controladores e dispositivos da aba Outros ainda precisam de teste em hardware real.

## 06/12/2026 — Verificar dispositivos e licença MIT

Em **Opções → Configurações**, o botão **Testar OpenRGB** virou **Verificar dispositivos**. Ele pede ao OpenRGB uma nova detecção e mostra tudo o que foi encontrado:

- tipo e nome de cada dispositivo, com pentes iguais agrupados (ex.: `ENE DRAM ×4`);
- zonas e quantidade de LEDs de cada conector da placa-mãe, inclusive os headers ARGB;
- aviso quando uma zona está sem LEDs configurados (ajuste em *Resize zone* no OpenRGB);
- dispositivos que o OpenRGB enxerga, mas que o app não controla (ex.: placa de vídeo).

A verificação roda em segundo plano, sem travar a janela, e leva até cerca de 10 segundos.

O repositório passou a ter a [licença MIT](../LICENSE).

### Verificação realizada

Os **89 testes automatizados passaram**. Uma verificação real no PC listou quatro memórias ENE DRAM e a ASUS TUF GAMING B550M-PLUS com as zonas *Aura Mainboard* (5 LEDs) e *Addressable RGB Header 1* (120 LEDs).

**Observação de hardware:** a placa tem um único header ARGB. Fans ligados na controladora do gabinete não aparecem para o OpenRGB e só respondem ao botão do gabinete.

## 02/12/2026 — Iluminação conforme uso da RAM

Na aba **Memórias**, a opção **Iluminar conforme uso da RAM** limita a área iluminada de cada pente à porcentagem de memória física usada no Windows. Ela está disponível na janela principal e no painel da bandeja.

- Funciona com as cores, branco, brilho e todos os efeitos existentes.
- Preenche cada pente da base para o topo. Com 40% de uso e cinco LEDs, duas posições ficam disponíveis para o efeito. Em 50%, são duas posições completas e a terceira com metade do brilho.
- Preserva pentes desligados e as seleções independentes dos demais pentes. A placa-mãe e a fita continuam com seu funcionamento próprio.
- Salva a opção com a seleção de cada pente. Começa desativada ao atualizar configurações antigas.
- Consulta o uso global da RAM a cada meio segundo pela API do Windows. Não mede o uso separado de cada módulo físico.
- Mostra o uso na janela e aplica o mesmo limite na prévia. Se a leitura ficar indisponível, informa o problema e mantém apagadas as posições limitadas.

### Verificação realizada

Os **87 testes automatizados passaram** no Windows. A cobertura inclui todos os efeitos combinados com o limite, porcentagens extremas e inválidas, brilho parcial na fronteira, diferentes quantidades de LEDs, pentes desligados, seleções independentes e preservação da placa-mãe.

A leitura real do uso da RAM funcionou. O controle da interface foi verificado em Tk isolado em 460×440, 800×620 e 1440×840. O executável foi gerado com PyInstaller, instalado localmente e reaberto. Uma consulta ao OpenRGB confirmou quatro memórias ENE DRAM e a placa ASUS TUF GAMING B550M-PLUS.

**Pendente:** conferir visualmente o novo limite nos LEDs físicos, incluindo orientação e proporção. A presença dos dispositivos no SDK não substitui essa verificação.

Implementação: commit 76e86d1.

## Melhorias anteriores incluídas neste envio

As mudanças abaixo estavam disponíveis na instalação local e acompanham a atualização do repositório:

- **Destinos dos efeitos no Geral:** selecionar Memórias, Placa-mãe e Fita conforme a compatibilidade. O Equalizador pode usar as memórias e a placa simultaneamente, compartilhando a captura de áudio. A prévia distingue os dois destinos. Commit fd46247.
- **Efeitos para quatro pentes e cores por LED:** novas opções de movimento e fluidos, Por LED Estático e Por LED Respiração, com paleta salva por endereço do módulo. Commit 8cb467d.
- **Catálogo e layout adaptável:** categorias visíveis, rolagem em janelas estreitas e correção da orientação do Quebra-blocos. Commit 25f753f.
- **Quebra-blocos:** efeito automático que exige quatro pentes detectados e selecionados. Commit f0688ba.
- **Mais fluidos:** Opala, Maré lunar, Âmbar e mel e Jardim de jade. Commit 2939065.
- **Controles rápidos:** seletor visual de efeitos e painel da bandeja com destinos, pentes, cores, brilho, velocidade e energia. Commit a89a2b7.
- **Efeitos e fontes reativas:** novas animações, Ambilight da tela, Equalizador do áudio de saída e Termômetro de CPU/GPU, além de velocidade de 0% a 100%. Commit 909200e.
