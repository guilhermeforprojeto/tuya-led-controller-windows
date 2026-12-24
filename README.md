# Controle LED Tuya para Windows — RGB+CCT na bandeja do sistema

Controle fitas LED Wi-Fi Tuya e Smart Life pelo computador Windows: ligar/desligar, escolher cores RGB, ajustar brilho e branco quente/frio. O **Controle LED** usa a Tuya Cloud API e fica na bandeja, perto do relógio.

**English:** A lightweight Windows system tray app to control Tuya / Smart Life Wi-Fi RGB+CCT LED strips using the Tuya Cloud API. [English instructions](README.en.md).

## Comece aqui

1. [Configure o projeto na Tuya](docs/configurar-tuya.md).
2. [Instale e gere o executável](#instalação-no-windows).
3. [Configure a fita no aplicativo](#primeira-abertura).
4. [Escolha como acompanhar a inicialização e o desligamento do PC](#iniciar-com-o-windows-e-desligar-os-leds-com-o-pc).

Projeto independente, sem vínculo oficial com Tuya, ASUS, OpenRGB ou Google. Os LEDs da placa-mãe e das memórias podem ser sincronizados com a fita [via OpenRGB](#leds-da-placa-mãe-e-das-memórias-openrgb).

## Interface

Tema escuro e limpo: poucas superfícies, seções separadas por espaço e título, fonte Segoe UI Variable (Windows 11), cantos contínuos (squircle) e raios concêntricos. A prévia mostra o nome e o brilho da cor; barras de brilho e temperatura aceitam clique, arraste, roda do mouse e setas. O ícone da bandeja, da janela e do executável mostra um LED na cor atual.

**Seletor de cores:** abas **Vivas** (cores puras, as mais fiéis no LED), **Aconchego**, **Foco**, **Pantone** (cores do ano de 2017 a 2026, aproximadas em HEX) e **Livre** (campo de matiz × intensidade e código HEX), com as cores **recentes**. Clique duplo usa a cor na hora. No LED o brilho é ajustado à parte, então tons escuros aparecem mais vivos.

Consulte o [guia completo de recursos e efeitos](docs/guia-completo.md) e o [histórico de versões](docs/versoes.md) para ver todos os controles, compatibilidades, testes e limitações.

## Recursos

- Ligar e desligar sem trocar a cor atual.
- Escolher cores RGB e ajustar brilho.
- Ajustar branco quente/frio em fitas e controladores RGBCCT compatíveis.
- Controlar cor, branco, efeito, brilho e energia pelo celular, com um QR Code e sem instalar nada.
- Manter o aplicativo na bandeja ao fechar a janela.
- Iniciar automaticamente após entrar na conta do Windows.
- Opcionalmente ligar os LEDs na inicialização automática.
- Opcionalmente tentar desligar os LEDs ao desligar ou reiniciar o PC.
- Consultar o estado da fita sob demanda, sem consultas contínuas.

## Compatibilidade e requisitos

| Item | Requisito |
| --- | --- |
| Sistema | Windows 10/11; a integração nativa ainda precisa de validação em diferentes PCs |
| Dispositivo | Controlador de luz Wi-Fi Tuya / Smart Life: RGB+CCT, só RGB ou só branco |
| Região | Todos os data centers da Tuya: América (oeste e leste), Europa (central e ocidental), Índia, Singapura e China |
| LEDs do PC | Opcional: qualquer placa-mãe, memória ou dispositivo que o OpenRGB reconheça |
| Rede | Acesso à internet no PC e no controlador |
| Tuya | Projeto com acesso válido à API, dispositivo vinculado e permissão de controle |
| Para gerar o EXE | Python 3.11 ou superior, com Python Launcher e Tcl/Tk |

Um dispositivo aparecer no Google Home não concede automaticamente acesso à API da Tuya. Esta versão não faz controle Bluetooth direto nem controle local pela rede. O data center é escolhido em **Opções → Configurações** e precisa ser o mesmo do projeto na Tuya.

## Instalação no Windows

1. [Baixe o Python para Windows](https://www.python.org/downloads/windows/). Inclua **Python Launcher** e **Tcl/Tk** na instalação.
2. Baixe o código deste repositório em **Code → Download ZIP** e extraia tudo.
3. Abra a pasta extraída e execute **Gerar_executavel.bat**.
4. Aguarde a instalação das dependências e a geração do programa.
5. Abra **dist → ControleLED.exe**.

O script precisa de internet na primeira montagem. Depois de gerado, o executável pode ser usado sem instalar Python na máquina de destino. O binário é gerado localmente; este pacote de código não inclui um EXE pré-compilado.

Para desenvolver, em PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe controle_led.py
```

Também há um workflow em **Actions → Build Windows** que gera o EXE como artefato de uma execução bem-sucedida. A geração não substitui o teste com um controlador real.

## Primeira abertura

Em **Opções → Configurações**, preencha:

| Campo | Onde encontrar |
| --- | --- |
| Access ID / Client ID | Overview do projeto Tuya vinculado à fita |
| Access Secret | Overview do mesmo projeto |
| Device ID | Devices → All Devices → linha do controlador |
| Data center do projeto | O mesmo selecionado no projeto Tuya (padrão: Western America) |

Clique em **Salvar e testar conexão**. Depois:

1. Clique em **Ligar**.
2. Escolha **Cor RGB** ou **Branco**.
3. Ajuste cor, brilho e, no modo branco, temperatura.
4. Clique no botão destacado **Aplicar cor e brilho** (ou **Aplicar branco e brilho**).

**Aplicar** também liga a fita. O menu **Opções → Atualizar estado da fita** somente consulta; **Ligar/Desligar** preserva o modo e a cor. O ajuste de temperatura precisa dos canais de branco da fita, não apenas de um controlador anunciado como RGBCCT.

## Abas e efeitos

- **Abas de dispositivo:** Geral, Fita, Placa-mãe, Memórias e, se ativada, Outros. Só aparecem as partes que o OpenRGB encontrou neste PC. Cada aba guarda a própria cor, o brilho e o efeito. Em Cor e Branco, **Aplicar em Geral** envia a mesma seleção para todos e a copia para as outras abas. Em **Geral → Efeitos**, marque um ou mais destinos: **Memórias**, **Placa-mãe** e **Fita**. Só os destinos marcados e compatíveis mudam; os demais conservam sua iluminação e seleção. Ligar/Desligar valem para a aba aberta, e o menu da bandeja liga/desliga tudo.
- **Modos:** Cor, Branco e Efeitos.
- **Programas que interferem nos LEDs:** use um controlador de iluminação por vez. **Opções → Programas que interferem nos LEDs** lista processos com nome e PID, serviços e componentes instalados. Compare o PID na aba **Detalhes** do Gerenciador de Tarefas. Os auxiliares `ArmourySocketServer.exe` e `ArmouryHtmlDebugServer.exe`, quando encontrados sem o controlador ou o app principal da ASUS, aparecem nessa lista sem gerar alerta. **Parar como administrador** pede confirmação do UAC para a ação e verifica depois se os processos pararam. A desinstalação é uma ação separada.
- **Painel da bandeja:** clique no ícone perto do relógio para abrir os controles rápidos. Escolha **Geral**, **Fita**, **Placa-mãe** ou **Memórias**. Em **Memórias**, marque os pentes que deseja controlar. O painel oferece cor, branco, efeito, brilho e velocidade, além de ligar e desligar. **Abrir controles** abre a janela na aba escolhida. Clique fora ou pressione Esc para fechar.
- **Rotinas por horário:** em Opções → Rotinas e perfis (ou no painel da bandeja). Escolha horário, dias e ação: aplicar a cor/efeito atual, ligar ou desligar. O PC precisa estar ligado no horário.
- **Perfis por jogo ou app:** escolha um programa aberto na lista (ou digite o .exe) e a cor/efeito. Enquanto ele estiver aberto (ou só em primeiro plano), os LEDs mudam; quando fecha, voltam às cores de antes. O primeiro perfil da lista tem prioridade.
- **Efeitos predefinidos:** Estático, Respirar, Piscar, Arco-íris, Ciclo de cores, Perseguição e Cintilar. A barra de velocidade ajusta os efeitos com ritmo próprio. A fita usa cenas Tuya (`scene_data_v2`), a placa-mãe usa os modos do OpenRGB nos clássicos, e as memórias têm efeitos calculados pelo aplicativo. Nos efeitos por software compatíveis, a placa também usa o modo **Direct** do OpenRGB. Respirar, Piscar e Perseguição usam a cor escolhida.

## LEDs da placa-mãe e das memórias (OpenRGB)

Com a opção **Sincronizar placa-mãe e memórias (OpenRGB)**, cada **Aplicar**, **Ligar** e **Desligar** também vale para a placa-mãe (inclusive headers ARGB) e para as memórias RGB. Pensado para a ASUS TUF GAMING B550M-PLUS com memórias ADATA/XPG DDR4; a detecção via SDK foi confirmada nesse ambiente. A orientação física dos efeitos e a nova proporção por uso da RAM ainda precisam de conferência visual.

Em outros PCs, o app se adapta ao que o OpenRGB encontra: sem placa-mãe RGB ou sem memórias RGB, a aba correspondente não aparece e o restante funciona normalmente. Marque **Incluir placa de vídeo, teclado, mouse e outros** em **Opções → Configurações** para controlar também os demais dispositivos na aba **Outros**. A opção começa desativada, para não mudar a iluminação deles sem você pedir. Se o OpenRGB estiver em uma pasta incomum, use **Localizar OpenRGB…**.

O SDK Aura do Armoury Crate não lista dispositivos nas versões atuais, por isso a integração usa o [OpenRGB](https://openrgb.org/):

1. No Armoury Crate, desative o controle de iluminação (ou pare o serviço **LightingService**). Os dois programas disputam o mesmo hardware.
2. Instale o OpenRGB 1.0 ou superior e abra-o **como administrador** na primeira vez (as memórias usam o barramento SMBus e exigem o driver PawnIO que o instalador oferece).
3. Confira se a placa e as memórias aparecem. Na aba **SDK Server**, clique em **Start Server** (porta 6742). Em **Settings**, ative iniciar com o Windows, minimizado, com o servidor ligado.
4. No Controle LED, abra **Opções → Configurações**, marque a sincronização e clique em **Verificar dispositivos**. O botão pede ao OpenRGB uma nova detecção (útil depois de ligar um cooler, fan ou fita ARGB) e lista o que foi encontrado, com as zonas e a quantidade de LEDs de cada conector.

O brilho é aplicado escurecendo a cor, e o modo Branco vira um tom quente/frio aproximado. Sem credenciais Tuya, o app funciona só com os LEDs do PC. Se a fita ou o OpenRGB falhar, o outro ainda recebe o comando e o rodapé mostra o aviso. A última seleção é lembrada e restaurada no PC ao iniciar com o Windows.

## Controlar pelo celular

1. No PC, abra **Opções → Controlar pelo celular…** (ou o mesmo item no menu da bandeja) e ligue **Permitir controle pelo celular**.
2. Se o Windows perguntar, permita o acesso em **redes privadas**.
3. Com o celular no mesmo Wi-Fi, aponte a câmera para o QR Code. A tela abre no navegador; se quiser, adicione-a à tela inicial.

O PC precisa estar ligado e com o app aberto. O recurso vem desligado. Quem tem o QR Code controla os LEDs, então não compartilhe fotos dele; **Desconectar todos os celulares** invalida os códigos anteriores. As chaves da Tuya nunca são enviadas ao celular. A conexão é HTTP, sem criptografia: use apenas em redes em que você confia.

Se o PC tem mais de uma rede, escolha o endereço na mesma janela. Com o [Tailscale](https://tailscale.com/) no PC e no celular, escolha o endereço **Tailscale** para tentar o acesso fora de casa (ainda não testado).

## Iniciar com o Windows e desligar os LEDs com o PC

Em **Opções → Configurações**, as opções são independentes:

| Opção | Comportamento |
| --- | --- |
| Iniciar aplicativo com o Windows | Inicia na bandeja após o login do usuário |
| Ligar LEDs ao iniciar com o Windows | Envia somente ligar; desmarcado, não altera a fita |
| Desligar LEDs ao desligar/reiniciar o PC | Tenta enviar desligar quando o Windows confirma o encerramento |

Mantenha o EXE numa pasta fixa antes de salvar. Se mover o arquivo, abra-o novamente e salve a configuração para atualizar o caminho. Se criou um atalho manual em `shell:startup`, remova esse atalho para evitar duas formas de inicialização.

O Controle LED inicia com as permissões normais da conta, sem confirmação do UAC a cada login. O Windows pede permissão administrativa quando você aciona uma operação que precisa dela, como parar os processos de iluminação ou desinstalar um componente. Para acesso aos LEDs das memórias, é o OpenRGB que pode precisar do driver PawnIO e de execução como administrador ou como serviço.

Fechar a janela mantém o aplicativo ativo. **Sair**, no menu da bandeja, encerra o programa e a integração. Bloquear a sessão, sair da conta, suspender e hibernar não acionam o desligamento dos LEDs nesta versão.

A tentativa de desligar tem um limite de aproximadamente três segundos e depende da rede, da nuvem Tuya e do aplicativo em execução. Não é garantida em desligamento forçado, queda de energia ou indisponibilidade de rede. Na inicialização automática, há até seis tentativas de ligar para lidar com rede ainda indisponível.

## Configuração e privacidade

As credenciais ficam em `%APPDATA%\ControleLED\config.json`, em texto local. Os registros de inicialização e encerramento ficam em `%APPDATA%\ControleLED\eventos.log`.

Não publique credenciais, tokens, seu arquivo `config.json` ou prints que mostrem o Secret. O código público não inclui Device ID pessoal nem chaves de acesso. As requisições são enviadas por HTTPS à Tuya.

## Problemas comuns

| Sintoma | O que conferir |
| --- | --- |
| Data center não selecionado | Adicione o data center correto ao projeto e selecione-o na página |
| Dispositivo não aparece | Região da conta e projeto; vinculação por QR Code no aplicativo correto |
| Dispositivo só permite leitura | Em All Devices, altere a permissão para controlável; confira a cota |
| Erro de assinatura / 1004 | Access ID e Secret do mesmo projeto, sem espaços; relógio do Windows correto |
| Sem permissão / 1106 | Serviços autorizados, região e permissão de controle do dispositivo |
| Falha após um período funcionando | Validade, cotas e condições do serviço IoT Core no painel Tuya |
| Não inicia com o Windows | Caminho do EXE, opção salva e bloqueios nas configurações de inicialização do Windows |
| LEDs não desligam com o PC | App aberto, opção marcada, internet disponível e registro em `eventos.log` |
| O celular não abre a tela | Mesmo Wi-Fi (não a rede de convidados), app aberto no PC, rede do Windows marcada como **Privada** e permissão do ControleLED no Firewall. Se houver VPN, escolha outro endereço na janela do QR Code |
| App já aberto | Procure o ícone na área de ícones ocultos, perto do relógio |
| Fans/cooler ARGB não mudam de cor | O app só alcança o que está ligado no conector ARGB da placa-mãe. Fans ligados no hub/controladora do gabinete seguem o botão do gabinete; ligue-os no header ARGB (com um divisor 3 pinos 5 V, se preciso) ou ponha o hub em modo sincronizado com a placa. Depois clique em **Verificar dispositivos** |

## Comandos Tuya utilizados

O app lê uma vez os comandos e as faixas que o controlador declara e converte cor, brilho e temperatura para eles. Os códigos abaixo são os preferidos; `bright_value`, `temp_value` e `colour_data` (escala 0–255 ou 0–1000) também funcionam. Em fitas só RGB, o branco é aproximado com as cores. Os efeitos na fita exigem `scene_data_v2`.

| Função | Comando |
| --- | --- |
| Ligar/desligar | `switch_led` |
| Modo branco/RGB | `work_mode` (`white` / `colour`) |
| Brilho branco | `bright_value_v2` (10–1000) |
| Temperatura | `temp_value_v2` (0–1000) |
| Cor RGB | `colour_data_v2` (`h`, `s`, `v`) |

A compatibilidade depende do mapeamento de comandos do produto. Não há promessa de suporte a todos os dispositivos Tuya. O acesso à API depende das condições e da validade do plano da Tuya; o aplicativo não garante gratuidade desse serviço.

## Validação

Os testes automatizados abrem o aplicativo inteiro, fora da tela, com a Tuya, o OpenRGB, os avisos e as permissões do Windows simulados. Eles não acessam a conta Tuya, a internet nem LEDs reais, e podem rodar com o Controle LED aberto. A comunicação com hardware diferente do usado no desenvolvimento ainda precisa de validação.

```powershell
py -3 -m unittest discover -s tests -v
```

### Organização do código

| Arquivo | Papel |
|---|---|
| `controle_led.py` | Entrada do aplicativo: cria a janela, a bandeja e liga as partes |
| `tuya_client.py`, `tuya_devices.py` | Tuya Cloud: assinatura, envio, regiões e tradução para cada controlador |
| `pc_rgb.py` | Placa-mãe, memórias e outros dispositivos pelo OpenRGB |
| `jobs.py`, `live_apply.py`, `memory_control.py` | Envio das seleções, aplicação ao vivo e pentes de memória |
| `phone.py`, `phone_page.py`, `phone_bridge.py` | Controle pelo celular |
| `automation.py`, `automation_control.py` | Rotinas por horário e perfis por jogo ou app |
| `conflicts.py`, `conflict_control.py` | Outros programas que disputam os LEDs |
| `interface.py`, `flyout.py`, `dialogs.py`, `settings_window.py`, `colour_picker.py` | Telas |
| `effects.py`, `fx.py`, `reactive_inputs.py` | Catálogo, cálculo dos efeitos e entradas reativas |
| `config_store.py` | Leitura e gravação da configuração |

## Licença

Distribuído sob a [licença MIT](LICENSE).

## Links oficiais

- [Tuya Developer Platform](https://platform.tuya.com/)
- [Tuya: criar e configurar projeto Smart Home](https://developer.tuya.com/en/docs/iot/smart-home-quick-start?id=Kbvwrxn6mngbd)
- [Tuya: vincular dispositivos](https://developer.tuya.com/en/docs/iot/link-devices?id=Ka471nu1sfmkl)
- [Tuya: endpoints e estrutura de requisição](https://developer.tuya.com/en/docs/iot/api-request?id=Ka4a8uuo1j4t4)
- [Tuya: assinatura da API](https://developer.tuya.com/en/docs/iot/new-singnature?id=Kbw0q34cs2e5g)
- [Tuya: controle de dispositivos com Python](https://developer.tuya.com/en/docs/iot/device-control-best-practice-python?id=Kav4zc0nphsn5)

Desenvolvido por **Guilherme Santana Santos**. [System Bee Solutions](https://systembee.com.br/).

## Memórias pente por pente

Ative **Iluminar conforme uso da RAM** para limitar as luzes de cada pente à porcentagem
atual de memória física em uso no Windows. Escolha qualquer cor, branco ou efeito:
a animação continua nas posições permitidas, da base para o topo. Em 50%, um pente de
cinco LEDs acende dois LEDs e metade do brilho do terceiro. Pentes desligados continuam
apagados; placa-mãe e fita conservam seu funcionamento. A opção fica na janela e na
bandeja, na aba **Memórias**, é salva com a seleção e começa desativada. A leitura é
atualizada a cada meio segundo; se ficar indisponível, os LEDs limitados ficam apagados.


Na aba **Memórias** aparecem os pentes **1, 2, 3, 4** e **Todos**. Escolha um ou mais e
ajuste a seleção ou use Ligar e Desligar: só os pentes marcados mudam, os outros ficam como
estão. Embaixo de cada pente há **Desligar/Ligar**, e **Apagar outros** apaga todos os não marcados.

- **Calibrar ordem:** acende um pente por vez e pergunta em qual encaixe da placa ele está
  (contando a partir do processador); no fim dá para conferir com **Piscar**, ajustar com as
  setas e salvar. Também dá para fazer à mão: o botão **Piscar** acende um pente de branco para você ver
  qual é qual, e as setas trocam a posição. Os efeitos andam do pente 1 para o último.
- Os efeitos das memórias são calculados pelo próprio app (cerca de 30 quadros por
  segundo), por isso ficam em ordem e sincronizados. A prévia da janela mostra o
  mesmo efeito, no mesmo ritmo; o ícone da barra fica fixo, na cor escolhida.
- Em **Memórias → Efeitos → Fluidos**, escolha **Aurora**, **Algodão-doce**, **Pôr do sol neon**,
  **Mar profundo**, **Opala**, **Maré lunar**, **Âmbar e mel**, **Jardim de jade** ou
  **Crepúsculo**.
  A barra **Velocidade** ajusta o ritmo de 0% (mais lento) a 100% (mais rápido).
- Em **Memórias → Efeitos → 4 pentes**, a aba **Movimento** reúne **Quebra-blocos**,
  **Teletransporte**, **Tensão**, **Contagem regressiva**, **Ritmo**, **Visor** e **Radar**.
  A aba **Fluidos** reúne **Chama**, **Plasma**, **Espiral**, **Ondas de água** e **Fogo realista**.
  Essas opções exigem quatro pentes reconhecidos pelo OpenRGB, todos selecionados.
- Na aba **Por LED**, escolha **Por LED Estático** ou **Por LED Respiração** e clique
  em **Editar cores por LED**. As cores ficam salvas e são compartilhadas pelos dois modos.
  A quantidade depende dos LEDs que o OpenRGB disponibiliza em cada pente. Quatro pentes
  com 12 LEDs endereçáveis cada exibem 48 posições no editor.
- Em **Temáticos**, **Matrix** usa a cor escolhida para a chuva digital.
- **Ambilight** acompanha as cores da tela principal. **Equalizador** usa a saída de áudio
  padrão do Windows e distribui graves, médios-graves, médios-agudos e agudos entre
  os quatro pentes quando todos estão selecionados. Ao incluir a **Placa-mãe** nos destinos
  do Geral, ela usa a mesma captura e resume as quatro bandas pelo pico. A prévia mostra as
  memórias acima e a placa no canto inferior direito. A tela e o áudio são processados
  localmente enquanto os efeitos estão em uso, sem gravar imagens ou áudio.
- **Termômetro** usa a maior temperatura disponível entre CPU e GPU no
  [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor).
  Para GPUs NVIDIA, também pode usar o `nvidia-smi` instalado com o driver. A cor vai de
  azul e verde a vermelho, e a prévia mostra a fonte e o valor em graus Celsius.
- O app precisa ficar aberto (pode ser só na bandeja) para os efeitos animados por software
  das memórias e da placa continuarem. O estado dos pentes e o efeito salvo da placa voltam
  ao abrir o app. Headers que informam zero LEDs ficam fora dessa saída.

## Cores puras e "Branco na cor"

O LED não funciona como o monitor: um canal em 10% quase não aparece na tela, mas no
LED acende 10% de verdade e mistura branco na cor (o vermelho fica "opaco"). Por isso o
app corrige cada cor antes de enviar (fita, placa-mãe e memórias): a cor chega pura e o
brilho não muda. O modo **Branco** não passa por essa correção.

Para clarear de propósito, use **Branco na cor** (abaixo das cores): 0% é a cor pura e
quanto mais alto, mais branca. Vale também para os efeitos.

## O que muda na hora e o que espera o clique

- **Placa-mãe e memórias** (OpenRGB, no próprio PC): mudam assim que você escolhe a cor,
  o efeito, o brilho ou o branco. Nas abas Placa-mãe e Memórias não há botão Aplicar.
- **Fita** (nuvem Tuya): só muda ao clicar em **Aplicar na fita**, para não mandar um
  comando pela internet a cada toque. Na aba Geral, o botão envia a seleção para a fita.
