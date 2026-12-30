# Guia completo da versão atual

Este guia descreve os recursos implementados até o commit 76e86d1, incluindo a opção de iluminação conforme uso da RAM. Consulte também o [histórico de versões](versoes.md) e as [instruções de instalação](../README.md#instalação-no-windows).

## Escolher o que será controlado

| Aba | Comportamento |
| --- | --- |
| Geral | Em Efeitos, permite marcar um ou mais destinos compatíveis. Em Cor e Branco, compartilha a seleção entre os destinos ativos. |
| Fita | Controla a fita Wi-Fi Tuya/Smart Life configurada. |
| Placa-mãe | Controla os dispositivos e zonas compatíveis expostos pelo OpenRGB. |
| Memórias | Permite selecionar pentes e manter cores, efeitos e energia independentes. |
| Outros | Opcional. Controla placa de vídeo, teclado, mouse, cooler e os demais dispositivos do OpenRGB. |

As abas do PC aparecem conforme o hardware encontrado pelo OpenRGB. No catálogo abaixo, os efeitos compatíveis com a placa-mãe também valem para **Outros**; os que não são clássicos exigem o modo Direct (ou Custom) no dispositivo.

Em Geral → Efeitos, destinos não marcados conservam sua iluminação e seleção. A fita aceita os sete efeitos clássicos. A placa usa modos de hardware nos clássicos e saída por software nos demais compatíveis. Efeitos desenhados para quatro pentes são exclusivos das memórias.

As memórias e a placa mudam ao selecionar cor, efeito, branco, brilho ou velocidade, com o controle OpenRGB habilitado. A fita usa o botão **Aplicar na fita**, pois os comandos passam pela nuvem Tuya. Ligar e Desligar atuam sobre o destino escolhido.

## Cores, branco, brilho e velocidade

- **Cor:** seletor com paletas Vivas, Aconchego, Foco, Pantone e Livre, cores recentes, matiz, intensidade e código hexadecimal. O clique duplo confirma a cor no seletor.
- **Branco na cor:** 0% preserva a cor pura; valores maiores misturam branco à cor. O brilho continua separado.
- **Branco:** ajusta a temperatura quente/fria. Nos LEDs do PC, o branco é uma aproximação RGB; a fita compatível utiliza seus canais de branco.
- **Brilho:** regula a intensidade. No PC, é aplicado aos valores RGB enviados.
- **Velocidade:** 0% significa o ritmo mais lento e 100% o mais rápido, sem representar pausa. Efeitos estáticos e reativos não oferecem o mesmo controle de ritmo dos efeitos temporizados.

Efeitos com cores próprias não usam a cor principal para definir sua paleta. Matrix usa a cor selecionada. Os dois efeitos Por LED usam a paleta individual salva no editor.

## Catálogo completo de efeitos

São **37 efeitos** no catálogo de memórias. As categorias aparecem na janela e na bandeja; a disponibilidade depende do destino e da seleção de pentes.

| Efeito | Categoria | Destinos compatíveis | Origem das cores |
| --- | --- | --- | --- |
| Estático | Clássicos | Memórias, placa-mãe e fita | Cor escolhida |
| Respirar | Clássicos | Memórias, placa-mãe e fita | Cor escolhida |
| Piscar | Clássicos | Memórias, placa-mãe e fita | Cor escolhida |
| Arco-íris | Clássicos | Memórias, placa-mãe e fita | Cores próprias ou fonte reativa |
| Ciclo de cores | Clássicos | Memórias, placa-mãe e fita | Cores próprias ou fonte reativa |
| Perseguição | Clássicos | Memórias, placa-mãe e fita | Cor escolhida |
| Cintilar | Clássicos | Memórias, placa-mãe e fita | Cores próprias ou fonte reativa |
| Aurora / Nebulosa | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Algodão-doce | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Pôr do sol neon | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Mar profundo | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Opala | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Maré lunar | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Âmbar e mel | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Jardim de jade | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Crepúsculo | Fluidos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Quebra-blocos | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Teletransporte | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Tensão | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Contagem regressiva | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Ritmo | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Visor | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Radar | 4 pentes / Movimento | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Chama | 4 pentes / Fluidos | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Plasma | 4 pentes / Fluidos | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Espiral | 4 pentes / Fluidos | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Ondas de água | 4 pentes / Fluidos | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Fogo realista | 4 pentes / Fluidos | Memórias; quatro detectadas e selecionadas | Cores próprias ou fonte reativa |
| Por LED Estático | 4 pentes / Por LED | Memórias; quatro detectadas e selecionadas | Paleta por LED |
| Por LED Respiração | 4 pentes / Por LED | Memórias; quatro detectadas e selecionadas | Paleta por LED |
| Ambilight · Tela | Reativos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Equalizador · Áudio | Reativos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Termômetro · CPU/GPU | Reativos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Cyberpunk | Temáticos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Noite estrelada | Temáticos | Memórias e placa-mãe | Cores próprias ou fonte reativa |
| Matrix · Chuva digital | Temáticos | Memórias e placa-mãe | Cor escolhida |
| Fogo / Lava | Temáticos | Memórias e placa-mãe | Cores próprias ou fonte reativa |

Os nomes de hardware disponíveis variam entre controladores. Nos efeitos clássicos da placa, o aplicativo procura os modos OpenRGB compatíveis e pode recorrer a Direct/Static quando o modo solicitado não existir. A aparência pode variar entre a fita, a placa e as memórias.

## Controle individual das memórias

Selecione um ou mais pentes antes de ajustar a iluminação. Os outros mantêm o estado anterior. Os comandos individuais de energia permitem ligar ou desligar cada pente, e **Apagar outros** desliga os não selecionados.

Use **Calibrar ordem** para identificar a posição física. O aplicativo ilumina um módulo por vez; o botão **Piscar** ajuda a reconhecê-lo e as setas permitem corrigir a sequência. A ordem salva acompanha os efeitos que percorrem os pentes.

A quantidade de LEDs vem do OpenRGB. A instalação local de referência reportou cinco LEDs em cada um de quatro módulos ENE DRAM. Isso não significa que todo modelo de memória tenha cinco LEDs ou a mesma orientação física.

### Iluminar conforme uso da RAM

1. Abra **Memórias**, na janela ou na bandeja.
2. Selecione os pentes que deseja ajustar.
3. Escolha uma cor, branco ou efeito.
4. Ative **Iluminar conforme uso da RAM**.

A opção limita as posições disponíveis para o efeito em cada pente, da base para o topo. Ela utiliza o **uso total da memória física do Windows**, não um uso individual medido por módulo. Todos os pentes com a opção habilitada recebem a mesma proporção, considerando sua própria quantidade de LEDs.

| Uso da RAM | Resultado em um pente de cinco LEDs com cor estática |
| --- | --- |
| 0% | Todas as posições apagadas |
| 20% | Uma posição completa |
| 40% | Duas posições completas |
| 50% | Duas posições completas e a terceira com metade do brilho |
| 80% | Quatro posições completas |
| 100% | Todas as posições disponíveis |

Com efeitos animados, o conteúdo continua se movimentando nas posições permitidas. Uma posição permitida pode estar apagada pelo próprio efeito, como durante um piscar. A opção limita a iluminação; ela não força todo LED permitido a permanecer aceso.

A leitura ocorre a cada meio segundo pela API GlobalMemoryStatusEx. O controle começa desativado em configurações antigas e é salvo com a seleção. Pentes desligados continuam apagados. A placa-mãe e a fita não recebem esse limite. Se a fonte de uso estiver indisponível, as posições limitadas permanecem apagadas e a janela informa o estado da leitura.

### Efeitos de quatro pentes e editor por LED

As três subdivisões de **4 pentes** são Movimento, Fluidos e Por LED. Todos os efeitos dessa categoria exigem exatamente quatro pentes detectados e selecionados. A disponibilidade é reapurada; se o conjunto deixar de satisfazer a exigência, o efeito fica apagado até o grupo voltar a estar completo.

Em **Por LED Estático** ou **Por LED Respiração**, abra **Editar cores por LED**. Cada posição pode ter uma cor própria, salva pelo endereço do módulo. Os dois modos compartilham essa paleta e respeitam a quantidade real de LEDs reportada. No modelo lógico do editor e da prévia, a primeira posição corresponde à base.

## Fontes reativas

| Efeito | Fonte e comportamento |
| --- | --- |
| Ambilight · Tela | Amostra a tela principal e distribui cores por largura e altura nas memórias. |
| Equalizador · Áudio | Lê a saída padrão do Windows por WASAPI loopback. Com os quatro pentes selecionados, distribui graves, médios-graves, médios-agudos e agudos. |
| Termômetro · CPU/GPU | Usa a maior temperatura disponível de CPU/GPU via LibreHardwareMonitor; para NVIDIA, também tenta nvidia-smi. |

Ao escolher Equalizador em Geral e marcar Memórias e Placa-mãe, ambos usam a mesma captura. A placa resume as bandas pelo maior nível, enquanto as memórias representam as bandas. A prévia coloca as memórias acima e a placa no canto inferior direito.

Capturas de tela e áudio são processadas localmente enquanto necessárias. O aplicativo mantém amostras de cores e níveis; não grava imagens ou áudio. A fonte reativa pode ficar ativa também para a prévia aberta. Sem sensor ou dispositivo disponível, a interface apresenta o estado da fonte.

## Janela, bandeja e restauração

A janela adapta a disposição à largura: uma coluna com rolagem quando estreita e duas colunas quando há espaço. O catálogo mantém categorias e amostras visuais. O painel da bandeja oferece destinos, seleção de pentes, cor/branco, efeitos, velocidade, brilho e energia. Há rolagem quando o conteúdo ultrapassa a altura disponível.

Fechar a janela mantém o aplicativo na bandeja. **Sair** encerra o aplicativo. Os efeitos por software das memórias e da placa precisam do programa aberto; o estado salvo dos pentes e o efeito por software da placa são retomados ao reabrir. O ícone permanece fixo para evitar animação contínua na barra.

Headers que reportam zero LEDs não recebem a saída por software. Se o OpenRGB ainda não enumerar memórias salvas durante a recuperação, o cliente pode solicitar uma nova detecção e atualizar os índices dos dispositivos.

## Controle pelo celular

Os comandos do celular seguem as mesmas regras de compatibilidade da janela: cada grupo de efeitos informa as peças que ele não muda. Em **Tudo**, só o que foi mexido é alterado em cada peça. Nas memórias, o comando vale para todos os pentes; o ajuste pente por pente continua na janela do PC.

O app escuta só no endereço mostrado, na porta 8765 (ou uma das quatro seguintes, se ela estiver ocupada). Se o endereço do PC mudar, escaneie o código de novo.

## Rotinas, perfis e inicialização

- **Rotinas:** horário, dias da semana e ação de aplicar seleção, ligar ou desligar. O computador e o aplicativo precisam estar ativos no horário.
- **Perfis por programa:** seleção por nome do executável, enquanto aberto ou apenas em primeiro plano. O primeiro perfil compatível na lista tem prioridade. Quando o perfil deixa de valer, o aplicativo restaura a seleção anterior.
- **Inicialização com Windows:** inicia após o login e pode permanecer na bandeja. Mantenha o executável em uma pasta fixa.
- **Ligar ao iniciar** e **desligar ao encerrar/reiniciar:** preferências independentes. O desligamento é uma tentativa de envio durante o encerramento confirmado pelo Windows.

Bloquear a sessão, suspender e hibernar não equivalem ao encerramento do Windows. A restauração completa após uma nova inicialização normal continua como verificação pendente no ambiente local.

## Requisitos e diagnóstico

A fita precisa de credenciais válidas na Tuya Cloud e de um controlador compatível com os comandos RGB+CCT. A configuração regional e o passo a passo estão no [README](../README.md) e em [Configurar Tuya](configurar-tuya.md).

Para placa e memórias, habilite o controle OpenRGB e mantenha seu SDK Server disponível na porta configurada (padrão 6742). Detecção SMBus e permissões dependem do hardware e da instalação do OpenRGB. Evite controladores concorrentes tentando escrever simultaneamente nos mesmos LEDs.

**Programas que interferem nos LEDs** lista processos com nome/PID, serviços e componentes instalados. Auxiliares ASUS isolados podem constar no diagnóstico sem representar um alerta de conflito. **Parar como administrador** solicita UAC para essa ação e confere se os processos pararam; desinstalar é uma ação separada. A inicialização normal do Controle LED utiliza manifesto asInvoker.

## Verificação e limites da versão

- Passaram **87 testes locais** no Windows, incluindo todos os efeitos combinados com a máscara de uso, LEDs parciais, limites inválidos, pentes desligados, seleção independente e preservação da placa.
- A leitura real de uso da RAM foi exercitada. Os controles foram verificados em Tk isolado em 460×440, 800×620 e 1440×840.
- O executável foi gerado, instalado localmente e reaberto. O SDK confirmou quatro memórias e a placa de referência.
- O [GitHub Actions do envio](https://github.com/guilhermeforprojeto/tuya-led-controller-windows/actions/runs/46829176968) aprovou testes, compilação e upload do artefato ControleLED-Windows.
- Falta conferir visualmente a orientação e a proporção da nova opção nos LEDs físicos. A detecção no SDK e a prévia não comprovam esse resultado físico.
- Os modos futuros Desenho por arraste e Avançado, e sua extensão à placa-mãe, não fazem parte desta entrega.

## Atualizar e desfazer uma atualização

Antes de substituir o executável, encerre o programa e guarde uma cópia da versão anterior. Preserve sua configuração local; ela pode conter credenciais e não deve ser publicada. Reabra a nova versão e confirme a conexão com os dispositivos.

Para desfazer, encerre a versão atual e restaure o executável anterior. No código, a funcionalidade de uso da RAM está no commit 76e86d1 e pode ser revertida com git revert. A documentação não altera as configurações nem substitui o executável instalado.
