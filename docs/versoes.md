# Histórico de versões

O [guia completo](guia-completo.md) apresenta o catálogo dos 37 efeitos, compatibilidade por destino, controles, exemplos de uso e limitações da versão atual.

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
