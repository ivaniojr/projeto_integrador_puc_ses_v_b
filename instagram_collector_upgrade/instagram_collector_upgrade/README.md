# Coletor híbrido de comentários públicos do Instagram

## Limitações
- Não exige credenciais da conta-alvo. A opção **browser** usa somente o HTML visível de posts/reels públicos, sem autenticação, sem rolagem agressiva e sem contornar bloqueios. Pode retornar **zero comentários** devido à interface pública do Instagram; não é solução confiável para coleta completa.
- A opção **apify** usa o serviço especializado [apify/instagram-comment-scraper](https://apify.com/apify/instagram-comment-scraper), mediante token próprio e custos do provedor. O ator aceita URLs de **posts/reels**, não perfis. Verifique permissões e termos aplicáveis antes da coleta.
- Para monitorar `@saudegoias`, obtenha URLs de publicações públicas, por exemplo copiando links de posts/reels no navegador. Descoberta automática de todos os posts de um perfil **não** está implementada.
- Não coleta nome de usuário, perfil ou dados clínicos. Textos podem conter dados pessoais: revise antes de armazenar ou divulgar. Respeite LGPD, termos da plataforma e política institucional.
- Não há agendamento nem interface Streamlit nesta versão; a coleta é executada por comando e produz CSV ou insere diretamente no banco.

## Instalação no projeto existente (Windows CMD)
Copie a pasta `collector`, `compose.collector.yaml` e `.env.collector.example` para a raiz do projeto `sesgo-instagram`. Não substitua seu `compose.yaml`.

Construa o serviço:

```cmd
docker compose -f compose.yaml -f compose.collector.yaml --profile collector build collector
```

Se seu arquivo principal se chama `docker-compose.yml` em vez de `compose.yaml`, substitua o nome no comando.

### Teste local sem conta Instagram
```cmd
docker compose -f compose.yaml -f compose.collector.yaml --profile collector run --rm collector --provider browser --url "https://www.instagram.com/p/COLE_UM_CODIGO_REAL/" --limit 20
```

O arquivo será criado em `collector-output\comentarios.csv`. Retorno vazio pode ser normal.

### Serviço especializado Apify
Configure `APIFY_TOKEN` no `.env` do projeto (não no `.env.collector.example`). Depois:

```cmd
docker compose -f compose.yaml -f compose.collector.yaml --profile collector run --rm collector --provider apify --url "https://www.instagram.com/p/COLE_UM_CODIGO_REAL/" --limit 20
```

O provedor pode cobrar pela execução. Verifique a cobrança antes de iniciar.

### Inserção direta no PostgreSQL
O projeto Streamlit já usa `DATABASE_URL`. Configure a mesma variável para o coletor, no arquivo `.env`, usando `postgres` como host de rede Docker, e acrescente `--db` ao comando de coleta. Os registros serão inseridos na tabela existente `comments` com `ON CONFLICT DO NOTHING`.

Depois, abra o Streamlit e clique em **Classificar comentários**. Para atualizar HDFS/Hive, execute novamente o batch Spark existente.

### Importação manual pelo Streamlit
Mesmo sem `--db`, o CSV tem as colunas `comentario`, `post_url`, `data` e `id` e pode ser importado na aba **Importação**. A deduplicação da interface depende da combinação id + URL + texto; para melhor consistência, prefira `--db`.

## Segurança
- Não faça login automatizado, não burle CAPTCHA, rate limits ou bloqueios.
- Não compartilhe `APIFY_TOKEN`, senhas ou dados identificáveis em logs.
- O coletor não afirma que os comentários são completos nem representativos.
