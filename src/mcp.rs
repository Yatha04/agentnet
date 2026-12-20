use super::*;
use rmcp::{ErrorData, RoleServer, ServerHandler, ServiceExt, model::*, service::RequestContext};
struct AgentNet;
fn call(tool: &str, a: V) -> Result<V> {
    let v = match tool {
        "start" => create(&a, json!({}))?,
        "join" => status(&a, true)?,
        "status" => return status(&a, false),
        "finish" => finish(&a, None)?,
        "lifecycle" => control(&a, false)?,
        "recruit" => create(&a, json!({"reviewer":worker::target(s(&a,"reviewer"))?}))?,
        _ => bail!("Unknown tool"),
    };
    worker::schedule()?;
    Ok(v)
}
impl ServerHandler for AgentNet {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build()).with_server_info(Implementation::new("AgentNet",env!("CARGO_PKG_VERSION"))).with_instructions("Use start and join for existing sessions, recruit for an automatic tmux reviewer. Read files in place. Stay active with status after_step and wait_seconds 25 until done or blocked. Never ask for secrets.")
    }
    async fn list_tools(
        &self,
        _: Option<PaginatedRequestParams>,
        _: RequestContext<RoleServer>,
    ) -> Result<ListToolsResult, ErrorData> {
        Ok(ListToolsResult::with_all_items(
            serde_json::from_str(include_str!("tools.json")).unwrap(),
        ))
    }
    async fn call_tool(
        &self,
        r: CallToolRequestParams,
        _: RequestContext<RoleServer>,
    ) -> Result<CallToolResponse, ErrorData> {
        let result = tokio::task::spawn_blocking(move || {
            call(&r.name, V::Object(r.arguments.unwrap_or_default()))
        })
        .await
        .map_err(|_| ErrorData::internal_error("Worker failed", None))?;
        Ok(match result {
            Ok(v) => CallToolResult::success(vec![ContentBlock::text(v.to_string())]),
            Err(e) => CallToolResult::error(vec![ContentBlock::text(e.to_string())]),
        }
        .into())
    }
}
pub fn serve() -> Result<()> {
    tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?
        .block_on(async {
            AgentNet
                .serve(rmcp::transport::stdio())
                .await?
                .waiting()
                .await?;
            Ok(())
        })
}
