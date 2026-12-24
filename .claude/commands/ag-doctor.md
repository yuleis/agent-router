若 maven.pom_found 为 true，列出 launcher_found、java_home_set，提醒本地依赖未验证。maven_home_missing_or_invalid 表示启动宿主前需要指定 MAVEN_HOME 或 M2_HOME 才能进行独立 Maven 验证，仅影响这项能力。

请只调用 agent_doctor，列出当前项目、允许的执行器、角色选择和诊断警告。若凭据文件在工作区中，建议在接入真实项目时改用机器级文件。解释这是本机静态检查，不验证登录、远程额度、模型权限或网络。不读取配置文件和密钥，不改配置，不启动任务。
