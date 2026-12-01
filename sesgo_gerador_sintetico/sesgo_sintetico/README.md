# Gerador de dados sintéticos — SES-GO

## Uso no CMD do Windows

Extraia esta pasta na raiz de `sesgo-instagram` e execute:

```cmd
python sesgo_sintetico\gerar_dados.py --quantidade 10000 --cenario misto --saida sesgo_sintetico\saida
```

Não precisa de bibliotecas adicionais nem de acesso ao Instagram.

Arquivos produzidos:
- `comentarios_importacao.csv`: compatível com a aba **Importação** do Streamlit (`comentario`, `post_url`, `data`, `id`).
- `gabarito.csv`: sentimento e assunto esperados e curtidas **simuladas** de cada comentário.
- `publicacoes.csv`: publicações e métricas **simuladas**.

## Importação no projeto existente

1. Acesse http://localhost:8501, aba **Importação**.
2. Importe `sesgo_sintetico\saida\comentarios_importacao.csv`.
3. Classifique os comentários por **Regras demonstrativas** primeiro, para um teste rápido. A classificação por IA em CPU pode ser demorada para 10.000 registros.
4. Execute o Spark e as consultas Hive como anteriormente.

## Cuidados de integração

- A aplicação atual calcula o ID no PostgreSQL como SHA-256 de `id + '|' + post_url + '|' + comentario`. Assim, o `id` em `gabarito.csv` **não corresponde diretamente** a `comments.id`. Para avaliar precisão/recall/F1, faça a correspondência pelo ID de origem, URL e texto ou adapte o importador para preservar `source_id`.
- Os CSVs de curtidas e publicações **não são importados automaticamente** pelo Streamlit atual. Precisam de tabelas e uma rotina de carga próprias para aparecer no dashboard.
- O Streamlit atual importa CSV em uma transação com um INSERT por linha e classifica comentários individualmente. 10.000 comentários podem demorar; não é um teste de desempenho otimizado. Faça backup do banco antes de importar grandes volumes.
- A importação atual define `source='csv'` por padrão. Os registros sintéticos não serão identificados como sintéticos no banco até adaptarmos o importador. **Não misture estes dados com dados reais sem implementar essa identificação.**
- Comentários repetidos são intencionais: simulam linguagem recorrente. Cada linha tem ID sintético único para evitar colisões na importação.
- O gabarito reflete o sentimento **intencional** da frase gerada; não é rotulação humana nem medida de qualidade em dados reais.
- `example.invalid` é um domínio reservado para URLs fictícias; não representa publicações existentes.
