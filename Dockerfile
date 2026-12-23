# qedfy-mcp — stdio MCP server. No wallet key is set here: free tools (status, quote, validate, max_safe_payout,
# check_safe_usdc, verify_receipt) work as is; paid tools need QEDFY_AGENT_KEY_FILE or QEDFY_AGENT_PRIVATE_KEY at run time.
FROM python:3.12-slim
WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir .
ENTRYPOINT ["qedfy-mcp"]
