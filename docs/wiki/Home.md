# Jarvis Autonomy

Jarvis Autonomy reúne tarefas agendadas, prompts, memórias, notícias e ferramentas MCP no Home Assistant.

## Começar

1. Instale o aplicativo e a integração complementar e escolha um agente de conversa em Settings.
2. Em Tasks, crie uma tarefa com texto direto e escolha um horário único, intervalo ou cron. Tarefas criadas no painel começam desativadas; tarefas criadas pelo MCP começam ativadas.
3. Em MCP tools, revise os módulos e ferramentas disponíveis ao agente. Eles começam ativos quando não há uma política salva; escolhas anteriores são preservadas.

## Prompts e tarefas

Prompts salvos aceitam até 15.000 caracteres e podem ser exportados juntos em JSON. Use o editor para criar, revisar, renderizar e compartilhar prompts. As ferramentas `prompts_create`, `prompts_list` e `prompts_render` são controladas individualmente no MCP.

Novas tasks usam texto de prompt direto. Os campos de slug e variáveis não fazem parte da criação ou edição de tasks. Referências antigas continuam disponíveis até a tarefa ser editada. Para renderizar um prompt salvo, use a ação nativa ou a ferramenta MCP de renderização, sujeita às permissões.

## Notícias e memórias

Em News, cadastre feeds RSS ou Atom públicos; novos feeds têm retenção padrão de 1 dia e compartilhamento MCP ativado. O MCP oferece `news_create_feed` quando habilitado. Artigos precisam ser compartilhados para acesso MCP. Em Memory, o botão Improve content with AI oferece sugestões a partir do AI Task configurado; revise antes de salvar. Use Export memories e Import memories para transferir arquivos JSON. A importação ignora duplicatas e memórias expiradas, cria cópias privadas e não substitui registros existentes.

Tasks únicas concluídas com sucesso são removidas após o prazo de retenção configurado (1 dia por padrão). Tasks recorrentes, malsucedidas e antigas sem prazo salvo são preservadas.

## Configurações

Allow MCP prompt execution vem ligado por padrão em novas configurações; escolhas já salvas são preservadas. As permissões das ferramentas e de compartilhamento continuam separadas. Ações podem ter efeitos por meio do agente configurado.

Leia [Prompts](../Prompts.md), [MCP tools](../MCP-Tools.md), [Tasks](../Task-Scheduler.md), [Memory](../Memory.md), [News](../News.md) e [Settings](../Settings.md) para detalhes.
