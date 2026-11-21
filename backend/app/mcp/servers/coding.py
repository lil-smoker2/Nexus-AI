"""Coding agent MCP server: workspace management, code context, project awareness."""

from __future__ import annotations

from typing import Any, Dict

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class CodingAgentMcpServer(BaseMcpServer):
    server_type = "coding"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _wm(self):
        from app.workspace import workspace_manager
        return workspace_manager

    def _ctx(self, workspace_id: str):
        from app.workspace.context import CodeContextEngine
        ws = self._wm().get(workspace_id)
        if not ws:
            return None
        return CodeContextEngine(ws["path"])

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        # Workspace management
        t(ToolDefinition("coding.workspace_create", "Create a new workspace", {"type": "object", "properties": {"path": {"type": "string"}, "name": {"type": "string"}}, "required": ["path"]}, "write"), self.workspace_create)
        t(ToolDefinition("coding.workspace_register", "Register an existing directory as a workspace", {"type": "object", "properties": {"path": {"type": "string"}, "name": {"type": "string"}}, "required": ["path"]}, "write"), self.workspace_register)
        t(ToolDefinition("coding.workspace_list", "List all workspaces", {"type": "object", "properties": {}}, "read"), self.workspace_list)
        t(ToolDefinition("coding.workspace_scan", "Scan a workspace: file tree, languages, deps, configs, git", {"type": "object", "properties": {"workspace_id": {"type": "string"}}, "required": ["workspace_id"]}, "read"), self.workspace_scan)
        # Code context
        t(ToolDefinition("coding.get_file", "Get file content with optional line range", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, "required": ["workspace_id", "path"]}, "read"), self.get_file)
        t(ToolDefinition("coding.search_symbols", "Search for symbols (functions, classes) in workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "query": {"type": "string"}, "language": {"type": "string"}}, "required": ["workspace_id", "query"]}, "read"), self.search_symbols)
        t(ToolDefinition("coding.search_code", "Search code content across workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "query": {"type": "string"}, "file_pattern": {"type": "string"}, "max_results": {"type": "integer"}}, "required": ["workspace_id", "query"]}, "read"), self.search_code)
        t(ToolDefinition("coding.relevant_files", "Find files relevant to a query", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "query": {"type": "string"}, "max_files": {"type": "integer"}}, "required": ["workspace_id", "query"]}, "read"), self.relevant_files)
        t(ToolDefinition("coding.track_changes", "Track changed/new files since last scan", {"type": "object", "properties": {"workspace_id": {"type": "string"}}, "required": ["workspace_id"]}, "read"), self.track_changes)
        # Code operations
        t(ToolDefinition("coding.create_file", "Create a new file in a workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["workspace_id", "path"]}, "write"), self.coding_create_file)
        t(ToolDefinition("coding.edit_file", "Edit/overwrite a file in a workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "path": {"type": "string"}, "content": {"type": "string"}}, "required": ["workspace_id", "path", "content"]}, "write"), self.coding_edit_file)
        t(ToolDefinition("coding.delete_file", "Delete a file in a workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "path": {"type": "string"}}, "required": ["workspace_id", "path"]}, "destructive"), self.coding_delete_file)
        t(ToolDefinition("coding.rename_file", "Rename/move a file in a workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "path": {"type": "string"}, "new_path": {"type": "string"}}, "required": ["workspace_id", "path", "new_path"]}, "write"), self.coding_rename_file)
        # Git integration
        t(ToolDefinition("coding.git_status", "Get git status for a workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}}, "required": ["workspace_id"]}, "read"), self.coding_git_status)
        t(ToolDefinition("coding.git_diff", "Get unstaged diff for a workspace", {"type": "object", "properties": {"workspace_id": {"type": "string"}}, "required": ["workspace_id"]}, "read"), self.coding_git_diff)
        t(ToolDefinition("coding.git_commit", "Stage and commit changes", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "message": {"type": "string"}, "files": {"type": "array", "items": {"type": "string"}}}, "required": ["workspace_id", "message"]}, "destructive"), self.coding_git_commit)
        t(ToolDefinition("coding.git_branch", "List or create a git branch", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "branch_name": {"type": "string"}}, "required": ["workspace_id"]}, "write"), self.coding_git_branch)
        # Project memory
        t(ToolDefinition("coding.project_remember", "Store a project-level memory item", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "category": {"type": "string"}, "key": {"type": "string"}, "value": {}}, "required": ["workspace_id", "category", "key", "value"]}, "write"), self.coding_project_remember)
        t(ToolDefinition("coding.project_recall", "Retrieve project memories", {"type": "object", "properties": {"workspace_id": {"type": "string"}, "category": {"type": "string"}, "query": {"type": "string"}}, "required": ["workspace_id"]}, "read"), self.coding_project_recall)

    def workspace_create(self, args: Dict[str, Any]) -> ToolResult:
        result = self._wm().create(args["path"], args.get("name"))
        return self._ok(result) if "error" not in result else self._err(result["error"])

    def workspace_register(self, args: Dict[str, Any]) -> ToolResult:
        result = self._wm().register(args["path"], args.get("name"))
        return self._ok(result) if "error" not in result else self._err(result["error"])

    def workspace_list(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._wm().list())

    def workspace_scan(self, args: Dict[str, Any]) -> ToolResult:
        result = self._wm().scan(args["workspace_id"])
        return self._ok(result) if "error" not in result else self._err(result["error"])

    def get_file(self, args: Dict[str, Any]) -> ToolResult:
        ctx = self._ctx(args["workspace_id"])
        if not ctx:
            return self._err(f"Workspace not found: {args['workspace_id']}")
        return self._ok(ctx.get_file(args["path"], int(args.get("start_line", 1)), args.get("end_line")))

    def search_symbols(self, args: Dict[str, Any]) -> ToolResult:
        ctx = self._ctx(args["workspace_id"])
        if not ctx:
            return self._err(f"Workspace not found: {args['workspace_id']}")
        return self._ok(ctx.search_symbols(args["query"], args.get("language")))

    def search_code(self, args: Dict[str, Any]) -> ToolResult:
        ctx = self._ctx(args["workspace_id"])
        if not ctx:
            return self._err(f"Workspace not found: {args['workspace_id']}")
        return self._ok(ctx.search_code(args["query"], args.get("file_pattern"), int(args.get("max_results", 50))))

    def relevant_files(self, args: Dict[str, Any]) -> ToolResult:
        ctx = self._ctx(args["workspace_id"])
        if not ctx:
            return self._err(f"Workspace not found: {args['workspace_id']}")
        return self._ok(ctx.get_relevant_files(args["query"], int(args.get("max_files", 10))))

    def track_changes(self, args: Dict[str, Any]) -> ToolResult:
        ctx = self._ctx(args["workspace_id"])
        if not ctx:
            return self._err(f"Workspace not found: {args['workspace_id']}")
        return self._ok(ctx.track_changes())

    # ---- Code operations (Step 11.3) ----

    def coding_create_file(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        return self._ok(wm.create_file(args["workspace_id"], args["path"], args.get("content", ""))) if "error" not in wm.create_file(args["workspace_id"], args["path"], args.get("content", "")) else self._err(wm.create_file(args["workspace_id"], args["path"], args.get("content", ""))["error"])

    def coding_edit_file(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.edit_file(args["workspace_id"], args["path"], args["content"])
        return self._ok(res) if "error" not in res else self._err(res["error"])

    def coding_delete_file(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.delete_file(args["workspace_id"], args["path"])
        return self._ok(res) if "error" not in res else self._err(res["error"])

    def coding_rename_file(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.rename_file(args["workspace_id"], args["path"], args["new_path"])
        return self._ok(res) if "error" not in res else self._err(res["error"])

    # ---- Git integration (Step 11.7) ----

    def coding_git_status(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.git_status(args["workspace_id"])
        return self._ok(res) if "error" not in res else self._err(res["error"])

    def coding_git_diff(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.git_diff(args["workspace_id"])
        return self._ok(res) if "error" not in res else self._err(res["error"])

    def coding_git_commit(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.git_commit(args["workspace_id"], args["message"], args.get("files"))
        return self._ok(res) if "error" not in res else self._err(res["error"])

    def coding_git_branch(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.git_branch(args["workspace_id"], args.get("branch_name"))
        return self._ok(res) if "error" not in res else self._err(res["error"])

    # ---- Project memory (Step 11.9) ----

    def coding_project_remember(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.project_remember(args["workspace_id"], args["category"], args["key"], args["value"])
        return self._ok(res) if "error" not in res else self._err(res["error"])

    def coding_project_recall(self, args: Dict[str, Any]) -> ToolResult:
        wm = self._wm()
        res = wm.project_recall(args["workspace_id"], args.get("category"), args.get("query"))
        return self._ok(res) if "error" not in res else self._err(res["error"])