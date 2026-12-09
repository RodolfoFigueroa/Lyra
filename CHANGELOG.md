# Changelog

## [0.28.0](https://github.com/RodolfoFigueroa/Lyra/compare/v0.27.0...v0.28.0) (2026-12-09)


### ⚠ BREAKING CHANGES

* Unify package structure

### Features

* Acquire complete provider inputs and their validation evidence ([5fefd22](https://github.com/RodolfoFigueroa/Lyra/commit/5fefd2275af379f30e5d4d5ba77a4846cbc7d134))
* Add benchmarks ([33b3d45](https://github.com/RodolfoFigueroa/Lyra/commit/33b3d45c34a58b00e8d1e0f1b9bb7b8958090ae2))
* Add dev command ([0cf1700](https://github.com/RodolfoFigueroa/Lyra/commit/0cf1700397ee5e39fc50b36d54c505e81e98f7db))
* Add durable execution reports ([533ea3c](https://github.com/RodolfoFigueroa/Lyra/commit/533ea3c63314c45867eb8286d92bfac620638a9e))
* Add GIS exports ([39c400d](https://github.com/RodolfoFigueroa/Lyra/commit/39c400d6359c33ec97e4f05abab98ed84da7ddfa))
* Add granularity for operations ([b5a890a](https://github.com/RodolfoFigueroa/Lyra/commit/b5a890a29e6ab8e2d3c06f27b4cbd7cec43aa7f3))
* Add intervention tracking ([3a7bc01](https://github.com/RodolfoFigueroa/Lyra/commit/3a7bc0100c1d82bfba34a06101b0b69aa02d9c2f))
* Add metric granularity ([5353973](https://github.com/RodolfoFigueroa/Lyra/commit/53539739b250a511030fcd4f6eb78a350ed61768))
* Add named output retrieval for MCP ([a37aaea](https://github.com/RodolfoFigueroa/Lyra/commit/a37aaea0358000ab08f68e6c46dcc4e40544eccd))
* Add operation filtering via Ibis ([079ecbb](https://github.com/RodolfoFigueroa/Lyra/commit/079ecbb2bf91c019dcffc4468c13668db275c613))
* Add result fetching interfaces ([146b4b4](https://github.com/RodolfoFigueroa/Lyra/commit/146b4b48f8880aaadeadf06b8cd2354af1a4ab1a))
* Add session memo and cache spills ([3c1b298](https://github.com/RodolfoFigueroa/Lyra/commit/3c1b298aeea4b16486a274601441971757a043b9))
* Cache per-node results ([9bfc0d4](https://github.com/RodolfoFigueroa/Lyra/commit/9bfc0d4129e39073e4853f8b138c0609922dc3dc))
* Capture effective request parameters once ([317eb28](https://github.com/RodolfoFigueroa/Lyra/commit/317eb282f3c0beaf3eb6eb439e9ca6aec2cc78ed))
* Clarify cache failure ownership and generation cleanup ([b637054](https://github.com/RodolfoFigueroa/Lyra/commit/b637054f755732111eff7a239cb42f690f0b5f6e))
* Enable parallel metric execution ([1f8d924](https://github.com/RodolfoFigueroa/Lyra/commit/1f8d924255e3acad51086f682b8f18fad53f7555))
* Evaluate named target as one request ([ce812c9](https://github.com/RodolfoFigueroa/Lyra/commit/ce812c954c696a6ee21f7cc7fb335ab986d8dcbb))
* Finish replacing the old application registry ([8bcb11f](https://github.com/RodolfoFigueroa/Lyra/commit/8bcb11fafae55cea64b69a60c315cc350c42cc61))
* Handle errors in parallel execution within a job ([10dc26c](https://github.com/RodolfoFigueroa/Lyra/commit/10dc26cb20b5ad018144541417002f320a26c632))
* Identify both runs and results using one ID ([024406a](https://github.com/RodolfoFigueroa/Lyra/commit/024406a2bfabbae9f1883b11042d4962648f3259))
* Identify equivalent interventions by their contents ([d7cb963](https://github.com/RodolfoFigueroa/Lyra/commit/d7cb963fa06674f89753dc7abe2e8077dcd1aa25))
* Implement native httpx clients ([fd97eb7](https://github.com/RodolfoFigueroa/Lyra/commit/fd97eb70ff34971f4c4ec8709fa536287ef39f64))
* Implement plugin discovery and normalize jobs ([e8a08f8](https://github.com/RodolfoFigueroa/Lyra/commit/e8a08f8288c80004e9568fff8443fc39218ae252))
* Improve behavioral testing policy ([7c7939c](https://github.com/RodolfoFigueroa/Lyra/commit/7c7939c0648865098823f177baf95bdb41f29051))
* Keep PostGIS operations and staging in its own connection ([1c11087](https://github.com/RodolfoFigueroa/Lyra/commit/1c1108760421cc8e91d7a049e9a56d5186eb61cb))
* Keep returned tables readable after closing a session ([1967b80](https://github.com/RodolfoFigueroa/Lyra/commit/1967b802723753c45febeeeb7a5f5a36f65f4142))
* Lazily build one parquet overlay per evaluation ([d1348bf](https://github.com/RodolfoFigueroa/Lyra/commit/d1348bf60eae4466632b23ef76829e0c840a9739))
* Make all workers share one queue ([29d2947](https://github.com/RodolfoFigueroa/Lyra/commit/29d2947852f74e9605aa7916dc614b746c072f66))
* Make fixtures exercise graph compiler consistently ([46dde9f](https://github.com/RodolfoFigueroa/Lyra/commit/46dde9f706483d4fc8d6c35a23fd169fde7784a5))
* Make one cache decision per metric invocation ([44cfb02](https://github.com/RodolfoFigueroa/Lyra/commit/44cfb0255f02f97219e27c24072e8b1a8aa3acd8))
* Make publication atomic and retries predictable ([4379e37](https://github.com/RodolfoFigueroa/Lyra/commit/4379e378634670ef7601961194d931cfd3ce4313))
* Make SQLite the default backend for result storage ([9d8ae61](https://github.com/RodolfoFigueroa/Lyra/commit/9d8ae61eda95dae8bd119bfae2429a8ed3344c6a))
* Move job result storage to SQLite ([20c90a3](https://github.com/RodolfoFigueroa/Lyra/commit/20c90a3bf10c00c9bb0b1b199baae8b5723b3a79))
* Normalize node contracts and derive redundant views ([b04f578](https://github.com/RodolfoFigueroa/Lyra/commit/b04f5789762f5ec1bdc7e3e419834e40a35b6127))
* Organize MCP server and add shared references ([32f32f8](https://github.com/RodolfoFigueroa/Lyra/commit/32f32f88b721adf0f2fee04636733053b1273b33))
* Publish selected evaluation atomically ([15fd048](https://github.com/RodolfoFigueroa/Lyra/commit/15fd048498c300ada1aebc4ae7041c4c5dafc6cf))
* Rebuild artifact storage around job results ([d8842ce](https://github.com/RodolfoFigueroa/Lyra/commit/d8842ce499d956b965950ffafb927571c4513d8f))
* Reopen target tables under one job ID ([830f6a4](https://github.com/RodolfoFigueroa/Lyra/commit/830f6a40e6fee5878e52484f02384f49cb54f4e2))
* Replace unit registry with Pint ([c67a442](https://github.com/RodolfoFigueroa/Lyra/commit/c67a442a1b302004817af09cd65ca60d313ba928))
* Report worker success only for a reopenable publication ([d0e00f4](https://github.com/RodolfoFigueroa/Lyra/commit/d0e00f41051af59f0130bf6fa6ba8a6c88ee597a))
* Retain location inputs and cache ([b706e8b](https://github.com/RodolfoFigueroa/Lyra/commit/b706e8b3b1699719012d27af3773180d3c1631d5))
* Reuse session resources when isolating evaluations ([02be683](https://github.com/RodolfoFigueroa/Lyra/commit/02be68387c6e138ddaff5ce2f06f4ce47c7109c8))
* Reuse unchanged added records across scenarios ([3d48635](https://github.com/RodolfoFigueroa/Lyra/commit/3d48635dde558d7528529bf7f18e3b973488d410))
* Revamp location providers. Add origins. ([514c539](https://github.com/RodolfoFigueroa/Lyra/commit/514c539fbbee4ce036577e7cdaf051833346b597))
* Separate computation identity from descriptive metadata ([38bc4cb](https://github.com/RodolfoFigueroa/Lyra/commit/38bc4cb5f5adbb3cec3852405ef02e4cb8756da5))
* Sessions can reuse validated metric outputs ([8a2e79e](https://github.com/RodolfoFigueroa/Lyra/commit/8a2e79ee1d7b5c8a89325eca6f7e723972a0d580))
* Share overlapping target requests ([f440bb2](https://github.com/RodolfoFigueroa/Lyra/commit/f440bb25fabe45e45ad04b581cfae8a0b9a02ab1))
* Share retrieval and polling in all clients ([40d2b2f](https://github.com/RodolfoFigueroa/Lyra/commit/40d2b2fa31d489486dbe12dd25f6905f2268e42c))
* Simplify API documentation generation procedure ([dc25755](https://github.com/RodolfoFigueroa/Lyra/commit/dc25755f16e45dffa49927d725d41c8de9586ae1))
* Simplify catalog compilation and execution ([f019620](https://github.com/RodolfoFigueroa/Lyra/commit/f019620d5f04ddd3edf95822740345b550c54da8))
* Simplify client transport and polling ownership ([ce68886](https://github.com/RodolfoFigueroa/Lyra/commit/ce68886ba7fb9d5135fe6d1e639276d2f3bb7842))
* Simplify geometry storage ([7b7ab82](https://github.com/RodolfoFigueroa/Lyra/commit/7b7ab82647c2a99a17ff692c9012e778fcab038b))
* Simplify plugin routing and discovery ([eba5fae](https://github.com/RodolfoFigueroa/Lyra/commit/eba5faec3d33a11b673964480126081891d8ff5c))
* Submit and retrieve a named job over HTTP ([09e6657](https://github.com/RodolfoFigueroa/Lyra/commit/09e6657aeb35cb1d6bd821a5c585b0c067a15291))
* Switch to Valkey for the RQ backend ([16ed7c6](https://github.com/RodolfoFigueroa/Lyra/commit/16ed7c6586f3a0c4113ff6a805c2575c31075278))
* Unify accepted-plan persistence and provenance ([0a57d1f](https://github.com/RodolfoFigueroa/Lyra/commit/0a57d1ff3a2d139215a264a11b72042fd5477a80))
* Unify description and result fetching across interfaces ([84c3f3e](https://github.com/RodolfoFigueroa/Lyra/commit/84c3f3e1a32472bfd9a6eb138ca22d1b50e9b577))
* Unify graph execution ([5ca5b13](https://github.com/RodolfoFigueroa/Lyra/commit/5ca5b13ae38066f90679b508384e4206170886ac))
* Unify location selection and interventions ([2376b28](https://github.com/RodolfoFigueroa/Lyra/commit/2376b285b96c51ce8ef59d04ae8f77c78b53a9f3))
* Unify package structure ([2b55c67](https://github.com/RodolfoFigueroa/Lyra/commit/2b55c674b85b5007837aaa773fc2bda4746c2a74))
* Use named jobs for both sync and async ([a890e25](https://github.com/RodolfoFigueroa/Lyra/commit/a890e25c9f767cd35c687db5f0337a115686d97b))
* Use origin revisions to determine reuse ([7849c18](https://github.com/RodolfoFigueroa/Lyra/commit/7849c1800f3885df9613821a6038443e3b583537))
* Validate producer tables once ([f683133](https://github.com/RodolfoFigueroa/Lyra/commit/f683133d75fe757ac050abf22457d554cd68f80e))
* Write and verify values in a caller-owned transaction ([976e460](https://github.com/RodolfoFigueroa/Lyra/commit/976e4604ca0474e6b600c82a0483a114607020ed))


### Bug Fixes

* Fix cache spillover behavior on parallel executions ([33e077e](https://github.com/RodolfoFigueroa/Lyra/commit/33e077e360070ad11c05584c7442f4951969cb4f))
* Fix implementation issues ([13aaac6](https://github.com/RodolfoFigueroa/Lyra/commit/13aaac6788573c84e2d31d5ed1d7accc2d3a597b))
* Fix partial cache hits when changing validator description ([b932abd](https://github.com/RodolfoFigueroa/Lyra/commit/b932abde048d78e2544c2a762ab19cbe030d5f0c))
* Fix result retrieval bug ([824f6ea](https://github.com/RodolfoFigueroa/Lyra/commit/824f6ea49b62b63d34baddc7443a03d6a0aedfee))
* Fix table validation performance when requesting paginated results ([0cc196d](https://github.com/RodolfoFigueroa/Lyra/commit/0cc196daca46329c0678ddddcccdedb6f8c67612))
* Share worker and local planning ([4529120](https://github.com/RodolfoFigueroa/Lyra/commit/452912051b000ed52f515b78d2e023a4714f6a72))


### Performance Improvements

* Improve test suite execution time ([7a50533](https://github.com/RodolfoFigueroa/Lyra/commit/7a50533cc73665a8b34fe13be2ef3062197d6cc3))
* Make cache spill storage shared ([4dd3806](https://github.com/RodolfoFigueroa/Lyra/commit/4dd3806774718c81ea17c5e0b44595cf3a302ecb))
* Reduce redundant intervention hashing ([84b5fe7](https://github.com/RodolfoFigueroa/Lyra/commit/84b5fe70855b40bc97f5bc08398291888ffdb43e))
* Reduce redundant serialization and validation when publishing ([7946212](https://github.com/RodolfoFigueroa/Lyra/commit/7946212a017578aa89b4a05f6078564a12e3f750))
* Remove Cartesian execution-plan validation at startup ([feb29c8](https://github.com/RodolfoFigueroa/Lyra/commit/feb29c8d32199632f50baf6d043c01d29a5378f4))

## [0.27.0](https://github.com/RodolfoFigueroa/Lyra/compare/lyra-v0.26.0...lyra-v0.27.0) (2026-11-03)


### Features

* Consolidate benchmarks into an asv suite ([7ff5693](https://github.com/RodolfoFigueroa/Lyra/commit/7ff56930b7d05863f589edf6632649f29a2503e8))
* Decouple Earth Engine from deployments ([2914f93](https://github.com/RodolfoFigueroa/Lyra/commit/2914f93813d461784cce5c93669944d83cf6e810))
* Define location operations ([ac7d9de](https://github.com/RodolfoFigueroa/Lyra/commit/ac7d9ded7cd407d29c6a7f7ecdb1ef19fb506a69))
* Implement bulk geometry export ([cd77a04](https://github.com/RodolfoFigueroa/Lyra/commit/cd77a040a4369edcaa672afc1609fa23f07e8452))
* Implement geometry export optimization ([9ea00b5](https://github.com/RodolfoFigueroa/Lyra/commit/9ea00b50a4321eac7497fcf6ba7654539bf4d6fc))
* Implement lazy-loading and utility methods for accessing locations ([9469a10](https://github.com/RodolfoFigueroa/Lyra/commit/9469a101115f144450b4200a5bc3438aeb8ceab7))
* Implement location schema optimization ([06a956e](https://github.com/RodolfoFigueroa/Lyra/commit/06a956e7fc30b109a169b28eb5d5be80a858ce0e))
* Improve capability layer ([aecb977](https://github.com/RodolfoFigueroa/Lyra/commit/aecb977287fa9506634d5ad61d1482339cae24dc))
* Improve location result API and ingestion ([99b6a31](https://github.com/RodolfoFigueroa/Lyra/commit/99b6a31f23dddade4e3e3304270945144a2cb664))
* Improve metric representation performance ([13c1fb5](https://github.com/RodolfoFigueroa/Lyra/commit/13c1fb5b22df2a695c1da53b78bb79eab3b5fd6b))
* Improve property buffer reads ([4970aa1](https://github.com/RodolfoFigueroa/Lyra/commit/4970aa11f1bc55ae3d0ed8f099cb2a6bd376858e))
* Make storage plan schema-preserving ([ac0dcc9](https://github.com/RodolfoFigueroa/Lyra/commit/ac0dcc9d5073bf2c00b16ec41ed7b6cb6d66a61a))
* Remove database requirement ([d118ce2](https://github.com/RodolfoFigueroa/Lyra/commit/d118ce2fdd619ed6b99e3227807e30acc279cd32))
* Remove double snapshot generation for locations ([f125e40](https://github.com/RodolfoFigueroa/Lyra/commit/f125e400f228d4d8143bf3bd9561743724dfac44))
* Remove scalar construction ([b9982de](https://github.com/RodolfoFigueroa/Lyra/commit/b9982dea96cf7b832d410cee4a023886bf5ad144))


### Bug Fixes

* Fix some failing docs tests ([7e7d3ba](https://github.com/RodolfoFigueroa/Lyra/commit/7e7d3ba593b6f0f8b9aa860a81314912ab5c8781))

## [0.26.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.25.0...lyra-v0.26.0) (2026-10-29)


### Features

* Add I/O resources ([bab1690](https://github.com/RodolfoFigueroa/lyra/commit/bab1690611aa71a811346c39d881f42e128839fe))
* Combine datasets into metrics ([3f9be3b](https://github.com/RodolfoFigueroa/lyra/commit/3f9be3b946676877dba432d046ee349a95e076ab))
* Implement caching ([ed660f3](https://github.com/RodolfoFigueroa/lyra/commit/ed660f3e2d902094f33454d4fa6f035864c71c53))
* Implement location providers ([1e75a96](https://github.com/RodolfoFigueroa/lyra/commit/1e75a961799e3b46192fd2c86f6a9401a76583cf))
* Migrate to pandera for output validation ([ddf2b15](https://github.com/RodolfoFigueroa/lyra/commit/ddf2b15d6c2b96cd1517daf487cd9cea5a2daf1b))

## [0.25.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.24.2...lyra-v0.25.0) (2026-10-28)


### Features

* Centralize resource ownership ([2d2b970](https://github.com/RodolfoFigueroa/lyra/commit/2d2b97008e557c8ba2c49ef0124355e4b6e66dea))
* Make the Postgres database optional ([e44856c](https://github.com/RodolfoFigueroa/lyra/commit/e44856c8ebfdbde2e757784b5744b2223b133f60))
* Remove automated SDK generation ([3e296a6](https://github.com/RodolfoFigueroa/lyra/commit/3e296a63edbe9bab41c21f20e7f4a93334cd7518))
* Simplify adapters ([ac5ba53](https://github.com/RodolfoFigueroa/lyra/commit/ac5ba53256cd89b873c46d2f3567ab1e9ad7a6f6))
* Simplify doc building and remove pre-commit action injection ([65d8f96](https://github.com/RodolfoFigueroa/lyra/commit/65d8f963a26059e65cd49e345e7aa4d34bea1f68))
* Simplify job status and results download ([40cbd32](https://github.com/RodolfoFigueroa/lyra/commit/40cbd32576cde41178d5adcacb9a5b01b5a5dd23))
* Unify MCP and API request shapes ([2915f72](https://github.com/RodolfoFigueroa/lyra/commit/2915f72c782656a409b20bc17fca23fd5bc0f35c))

## [0.24.2](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.24.1...lyra-v0.24.2) (2026-10-28)


### Documentation

* Improve docs content and publish stage ([d16b1d9](https://github.com/RodolfoFigueroa/lyra/commit/d16b1d986fb80d9bcc5defc171308e7956fe5b8e))

## [0.24.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.24.0...lyra-v0.24.1) (2026-10-28)


### Bug Fixes

* Misc. diagram rendering fixes ([8319030](https://github.com/RodolfoFigueroa/lyra/commit/831903020aae7d961cf9733f80686c29fb40625d))

## [0.24.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.23.0...lyra-v0.24.0) (2026-10-28)


### Features

* Improve mermaid diagram metadata ([3cea1dc](https://github.com/RodolfoFigueroa/lyra/commit/3cea1dc63061a1ca490a0d8f4b303618b9293e80))

## [0.23.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.22.0...lyra-v0.23.0) (2026-10-28)


### Features

* Add local execution mode ([dbcd97e](https://github.com/RodolfoFigueroa/lyra/commit/dbcd97e3dba9801538fff11895bce40f55148a17))
* Add mermaid diagram export ([3a7b93c](https://github.com/RodolfoFigueroa/lyra/commit/3a7b93c127d5690173eb5fa8c69c6c7f1e2b4d98))

## [0.22.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.21.0...lyra-v0.22.0) (2026-10-28)


### Features

* Add unit ([d1e367d](https://github.com/RodolfoFigueroa/lyra/commit/d1e367df35c926c29d46d8eed6cb3c7adf52e413))

## [0.21.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.20.0...lyra-v0.21.0) (2026-10-28)


### Features

* Implement dependency graph ([a08d6ed](https://github.com/RodolfoFigueroa/lyra/commit/a08d6ed47fc5f9a584e13e582cff1dcac05c4469))

## [0.20.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.19.0...lyra-v0.20.0) (2026-09-26)


### Features

* Add agent skill ([d035f27](https://github.com/RodolfoFigueroa/lyra/commit/d035f2738493c3c9ddd7c8e044d96dca1d7a95aa))
* Add CLI ([93c6dc0](https://github.com/RodolfoFigueroa/lyra/commit/93c6dc024e656e47235148afc8f445bd0e80a21e))
* Cleanup route dependencies ([994d705](https://github.com/RodolfoFigueroa/lyra/commit/994d7055c11772905e7fbc176875d9314f0edb82))
* Improve config handling and revamp doc generation ([0544f43](https://github.com/RodolfoFigueroa/lyra/commit/0544f43da68b4842399443bb59ba246bb2802f60))
* Migrate to rq ([65fed23](https://github.com/RodolfoFigueroa/lyra/commit/65fed23b7ce80be2d258b97e3d0c5b573a39f731))
* Refactor clients ([6b5540f](https://github.com/RodolfoFigueroa/lyra/commit/6b5540fb0759e020d5f76c26a89bac5d2cec70e8))
* Remove TUI ([42c5f49](https://github.com/RodolfoFigueroa/lyra/commit/42c5f49cad7e83fb6009e40d8fea5ce276ef0abb))
* Replace streaming with polling ([a6f3b3e](https://github.com/RodolfoFigueroa/lyra/commit/a6f3b3e4cf58521fbc52d3efe77d556909d26598))
* Simplify exports and doc generation ([c085cc9](https://github.com/RodolfoFigueroa/lyra/commit/c085cc9cd45a9fffed915e3248db14d5928368b5))
* Simplify plugin loading ([0887d1d](https://github.com/RodolfoFigueroa/lyra/commit/0887d1d9a7c9c733da267efd7c992032ba5eb9e2))
* Simplify plugin parsing ([ae54705](https://github.com/RodolfoFigueroa/lyra/commit/ae5470562ee3995db38f0c9a77cbf42a837e9c42))
* Simplify plugin representation ([1621ead](https://github.com/RodolfoFigueroa/lyra/commit/1621eadc9744335a42d3333f543e058f2f4106e1))
* Update MCP contracts ([f484f87](https://github.com/RodolfoFigueroa/lyra/commit/f484f8736309591126849e83843fc024c1fe9d4e))


### Bug Fixes

* Add units and metadata guidance ([7d7b7e8](https://github.com/RodolfoFigueroa/lyra/commit/7d7b7e86335522fd1156e3ebf6137f0b8dfd65fa))
* Clarify skill instructions. Narrow geometry types ([cb6c739](https://github.com/RodolfoFigueroa/lyra/commit/cb6c739d783e55319c370d61be0028b5c6091af7))
* Fix blocking release-please PR ([866ac4f](https://github.com/RodolfoFigueroa/lyra/commit/866ac4fd74f4ea45b9afbaeb7952eeb63c832a47))
* Fix some failing tests ([f5c16ce](https://github.com/RodolfoFigueroa/lyra/commit/f5c16ce26b1cdb185be697c12c910df04b88d8ee))
* Fix stale imports ([f2f557b](https://github.com/RodolfoFigueroa/lyra/commit/f2f557b1e4e27e65c7c0f2c8df0e9de722836255))
* Make skill instructions less specific ([b34279f](https://github.com/RodolfoFigueroa/lyra/commit/b34279fc0249237341ebf3622a137b7c7c3db3a5))
* Narrow skill requirements ([dfe79b5](https://github.com/RodolfoFigueroa/lyra/commit/dfe79b579b7b06e4e7a2ec39c021674d54933fa4))
* Normalize client behavior ([c6a971a](https://github.com/RodolfoFigueroa/lyra/commit/c6a971ac768a149c861aece86106d5043e245af5))
* Remove historical references from skill definitions ([8bc744a](https://github.com/RodolfoFigueroa/lyra/commit/8bc744a4dbe99600382164d2e685c0f5af65008e))
* Remove redundant table expansion ([127f9b0](https://github.com/RodolfoFigueroa/lyra/commit/127f9b0dbd6e137fcf920de0eb094f68801247bb))
* Remove some stale code and tests ([bdd2c0f](https://github.com/RodolfoFigueroa/lyra/commit/bdd2c0f095b515284b3cc97e3422f057a39734af))
* Simplify utility reducer ([daa60c6](https://github.com/RodolfoFigueroa/lyra/commit/daa60c6f8ef3bb556c3a22dc9dabbc72806f2135))

## [0.19.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.18.1...lyra-v0.19.0) (2026-07-28)


### Features

* Add astro docs ([3645d58](https://github.com/RodolfoFigueroa/lyra/commit/3645d586f5531e398561ad73c9dd4859a2cd6fdb))
* Add atomic config functions ([1a7b772](https://github.com/RodolfoFigueroa/lyra/commit/1a7b772e1536a29d8a1bbac5a44f74e068ce35fa))
* Add dynamic API generation ([e39bca5](https://github.com/RodolfoFigueroa/lyra/commit/e39bca591cfac29d6cf5bee1055c2d78f29eab68))
* Add flag to strip boilerplate from metric type info ([7806e48](https://github.com/RodolfoFigueroa/lyra/commit/7806e48837e2d512688af99f9eaa9616a601399f))
* Add fractional area metrics ([fb4277b](https://github.com/RodolfoFigueroa/lyra/commit/fb4277b236ae00d6ff4c4381f4bffbd68d28300c))
* Add initial plugin seeding ([da1a89a](https://github.com/RodolfoFigueroa/lyra/commit/da1a89a7e8a4df791e0787bafdfb1f11bd49d533))
* Add inspection cache ([2d9f2b6](https://github.com/RodolfoFigueroa/lyra/commit/2d9f2b6c470629f84ebd8e207d9a850b37549d90))
* Add interactive endpoints to TUI ([d6f7199](https://github.com/RodolfoFigueroa/lyra/commit/d6f71995e510068070131c344d655fa3cc38c2ac))
* Add job operation compatibility ([394ed33](https://github.com/RodolfoFigueroa/lyra/commit/394ed3363b3ab82bd7b5f405fb005a678b075167))
* Add list metrics MCP endpoint. Improve other endpoints definition ([3f7949c](https://github.com/RodolfoFigueroa/lyra/commit/3f7949c6594b0d8c7fe33c69361089bbd7c57187))
* Add metric discovery ([65e1e9c](https://github.com/RodolfoFigueroa/lyra/commit/65e1e9c450a7b2645c019c093fb06d47b4bd42dd))
* Add missing docstrings and misc. lint fixes ([2cd9b2b](https://github.com/RodolfoFigueroa/lyra/commit/2cd9b2bf8c91ffaaa146c9e081a741b59215b9b0))
* Add observability API routes ([83b1a23](https://github.com/RodolfoFigueroa/lyra/commit/83b1a2336af3216d175f3814f63fd0d688255ce5))
* Add phase 5 ([6215f95](https://github.com/RodolfoFigueroa/lyra/commit/6215f95f145d81de25ccadec64f59284df177513))
* Add plugin state runtime ([7a8d21b](https://github.com/RodolfoFigueroa/lyra/commit/7a8d21be888b7847b96dfabb95aad1fec617e9b9))
* Add pre-commit integration ([d1b366c](https://github.com/RodolfoFigueroa/lyra/commit/d1b366ce2484f2f3f1e65e24fe9361076cbf0eda))
* Add read-only features to TUI ([31da0eb](https://github.com/RodolfoFigueroa/lyra/commit/31da0eb4fe5fafe86b6548a61681a736f4bafc4a))
* Add support for batched columns ([c9098f2](https://github.com/RodolfoFigueroa/lyra/commit/c9098f2ee13ef90e2f8fbd905343a296499e2952))
* Add support for naming batched columns ([8116f7c](https://github.com/RodolfoFigueroa/lyra/commit/8116f7c340e5041b5b1685f50ee677b34555c092))
* Augment admin routes for config ([497f780](https://github.com/RodolfoFigueroa/lyra/commit/497f78076edd9e68bfc213900b94faf85c66fce5))
* Augment TUI feats ([eb1834e](https://github.com/RodolfoFigueroa/lyra/commit/eb1834eca053029e577bebb33b3a0f0f6947755d))
* **auth:** enforce the agent API boundary ([bd80c9b](https://github.com/RodolfoFigueroa/lyra/commit/bd80c9bc1f6110d9087759aefc8a21e05e5049dc))
* **auth:** rate-limit agent job submissions ([b5dd36a](https://github.com/RodolfoFigueroa/lyra/commit/b5dd36a02a1bc7f7c0bf59214c1e39f804533018))
* Centralize config ([ecc5d98](https://github.com/RodolfoFigueroa/lyra/commit/ecc5d98b35ab64888caa1db6b9239b2c6216bae9))
* Centralize job event handling ([0dd9ece](https://github.com/RodolfoFigueroa/lyra/commit/0dd9ecef298504af47547a84450595b4c44f429a))
* Centralize methods and contracts under SDK ([def5f91](https://github.com/RodolfoFigueroa/lyra/commit/def5f91f1f6ea2d58ffde87963a66224f8a4be89))
* Centralize plugin mutation actions ([5273dcc](https://github.com/RodolfoFigueroa/lyra/commit/5273dcc5855331c05e92924a188a31694699b535))
* Centralize release pipeline ([0eed021](https://github.com/RodolfoFigueroa/lyra/commit/0eed0216427bc4b8a0413ad0783e68e8fb46cd11))
* Change metric schema ([f246346](https://github.com/RodolfoFigueroa/lyra/commit/f246346c9363d9de88f28f198f54645f79dc96c1))
* Couple DB with worker state ([4dbcaa8](https://github.com/RodolfoFigueroa/lyra/commit/4dbcaa87e1361fbed970be9a59e300902dce28a3))
* Couple MCP server with app dist ([1b413d9](https://github.com/RodolfoFigueroa/lyra/commit/1b413d94233dc8e8e89142ae4cf4ed310ae4f82f))
* Decouple admin and consumer clients ([09d7521](https://github.com/RodolfoFigueroa/lyra/commit/09d7521553822a6048c51b9a0dcdd6b123291d72))
* Derive metric schema from function definitions ([348be93](https://github.com/RodolfoFigueroa/lyra/commit/348be932511f5d62086484c2433c48440e230850))
* Expose more models in the SDK ([413e185](https://github.com/RodolfoFigueroa/lyra/commit/413e185d88c85bc3cdd7709075a4185097732136))
* Implement background status cache ([bdcf5ad](https://github.com/RodolfoFigueroa/lyra/commit/bdcf5ad35f45c6b9e4f04bceb7db33b080b99f41))
* Implement first step of migration plan ([b8d7bb2](https://github.com/RodolfoFigueroa/lyra/commit/b8d7bb270b6fc1fb1765ad5ba8a8c832245dcc73))
* Implement second migration step ([41042c9](https://github.com/RodolfoFigueroa/lyra/commit/41042c9231757701cd9aa7ffa7d2d3340a77d6ff))
* Implement stage 3 ([8161df0](https://github.com/RodolfoFigueroa/lyra/commit/8161df062ffad0c4fde6af4df66175a43feb2cfd))
* Implement step 1 of v3 schema ([f49326c](https://github.com/RodolfoFigueroa/lyra/commit/f49326c885a27db8acd3082abac8068563a6c7b0))
* Implement step 1 of worker migration ([a605f60](https://github.com/RodolfoFigueroa/lyra/commit/a605f60f5c863d08696b78438879bba1d2b8870e))
* Implement step 2 of migration ([1b2950b](https://github.com/RodolfoFigueroa/lyra/commit/1b2950b62f03f2eb502fbbb2ba17d897496e3f79))
* Implement step 3 of migration ([1035069](https://github.com/RodolfoFigueroa/lyra/commit/1035069b3eadb9ad1bb4151b5c30d33cd2cba7ff))
* Implement step 4 ([e23b43b](https://github.com/RodolfoFigueroa/lyra/commit/e23b43b5e83c258e9e4d2edecc408302a46db044))
* Implement step 5 ([3168cd9](https://github.com/RodolfoFigueroa/lyra/commit/3168cd9b71b1ef8a928f5edb9b999c593a9bd97f))
* Improve config atomicity ([d63237f](https://github.com/RodolfoFigueroa/lyra/commit/d63237f8f7aab19175a928a06152029e480a8b0c))
* Improve database connection handling ([2336e6b](https://github.com/RodolfoFigueroa/lyra/commit/2336e6b6bcc9f6ffbf4cec6f6cf8926a53040615))
* Improve docs ([85046ef](https://github.com/RodolfoFigueroa/lyra/commit/85046ef562bbceda7eaf250f4e001bb4c554dc3d))
* Improve docs ([b30eb19](https://github.com/RodolfoFigueroa/lyra/commit/b30eb19012b3a160291e7f01fb2cff160a703d59))
* Improve documentation ([30df982](https://github.com/RodolfoFigueroa/lyra/commit/30df982fc747d598f3dd328221358a4c5af00fb3))
* Improve SDK and data endpoints ([0dcecd8](https://github.com/RodolfoFigueroa/lyra/commit/0dcecd8b596b042ef732a2ad30ede37ba21bd246))
* Improve serialization methods ([4a79649](https://github.com/RodolfoFigueroa/lyra/commit/4a79649b07018998735711f24b3d82ecc0ff40b9))
* Improve worker names ([d95c5e1](https://github.com/RodolfoFigueroa/lyra/commit/d95c5e166b25c06d6c8adb0b9d8cd3148c859c55))
* **jobs:** deduplicate idempotent submissions ([db6c422](https://github.com/RodolfoFigueroa/lyra/commit/db6c42261afc0bfa375d03f942b402d84294b1d0))
* **jobs:** persist immutable run provenance ([f00215c](https://github.com/RodolfoFigueroa/lyra/commit/f00215c78481048b06e615c893703178d368c9d9))
* Make location arg mandatory ([dad96f9](https://github.com/RodolfoFigueroa/lyra/commit/dad96f96691b512d9d8c4d2d7cba4a30cd38532c))
* **mcp:** add agent discovery utilities ([f50506b](https://github.com/RodolfoFigueroa/lyra/commit/f50506b6827845d18768b22c251e92c9a45afd5a))
* Move queue config from manifest to core ([f397f04](https://github.com/RodolfoFigueroa/lyra/commit/f397f045d6e6b1d40c759ee92ec0b8126b27695e))
* Move repo config and delete routes ([56d0fc2](https://github.com/RodolfoFigueroa/lyra/commit/56d0fc2c94ea04cb13da661f5561a1349fd817b8))
* Narrow accepted metric outputs ([3fda96c](https://github.com/RodolfoFigueroa/lyra/commit/3fda96c636b07a9d5720f097cacb9088f0a60f6f))
* Narrow user-supplied arg hints ([33f869b](https://github.com/RodolfoFigueroa/lyra/commit/33f869b479f7415cc53fb238313a1d9c9743dcf9))
* Offload config setting ([90e88eb](https://github.com/RodolfoFigueroa/lyra/commit/90e88eb8f20518b9f995a2bddc27c43f931edbcd))
* Offload input description to decorator ([ad1ebf9](https://github.com/RodolfoFigueroa/lyra/commit/ad1ebf9058d9aa5cfb5cb64cb8fc88628fef891c))
* Overhaul MCP into a more understandable version ([2e72902](https://github.com/RodolfoFigueroa/lyra/commit/2e72902f637f931adf29dc5545eb85882920a8ea))
* Refactor some routes ([d24b98b](https://github.com/RodolfoFigueroa/lyra/commit/d24b98b602cc3c800a28a8599e94b9867416c412))
* Refactor types and tighten assertions ([7d6264f](https://github.com/RodolfoFigueroa/lyra/commit/7d6264fb31b8fbcc16dff060f46f32d4cf7a59bc))
* Remove obsolete routes ([0e65c6c](https://github.com/RodolfoFigueroa/lyra/commit/0e65c6c0f4e7e0a6bf0eabb8e97c2875a45b04cc))
* Reorg routes ([1369ee6](https://github.com/RodolfoFigueroa/lyra/commit/1369ee6a55a7cd28a5e2d5c591a6cf0f50c3f838))
* **results:** expose reproducible result descriptors ([c68150f](https://github.com/RodolfoFigueroa/lyra/commit/c68150fd3664ead0f72be27f3ead76c732ffdcb7))
* **results:** return authenticated absolute downloads ([de9d241](https://github.com/RodolfoFigueroa/lyra/commit/de9d241e9c6df7eb87374b4a8fe9610b13d41848))
* Revamp documentation ([3877563](https://github.com/RodolfoFigueroa/lyra/commit/3877563a93c07d9c12cdfb0c051decd694c4ca24))
* Scaffold TUI package ([524c672](https://github.com/RodolfoFigueroa/lyra/commit/524c672670c452f5fa97fe908c61e268c3ab9bc9))
* Slim down docker image ([4cab9d0](https://github.com/RodolfoFigueroa/lyra/commit/4cab9d079696c47c6aad36a629571315c0cd5211))
* Start centralizing config ([e862b00](https://github.com/RodolfoFigueroa/lyra/commit/e862b006961b53d5b77ffe3c437276212d46e1b1))
* Start implementation for local plugin state loading ([46da5d8](https://github.com/RodolfoFigueroa/lyra/commit/46da5d89c013b542c5a6a6ee430a41ce05492bf1))
* Structure metrics endpoint response ([57a6810](https://github.com/RodolfoFigueroa/lyra/commit/57a6810e19d7dded33ee06a9a2c2996e472bcddf))
* Support local plugins ([8586b92](https://github.com/RodolfoFigueroa/lyra/commit/8586b92c9910179df1ea2fa2c5a9502b1ea5eede))
* Test Redis connection ([c55ecaf](https://github.com/RodolfoFigueroa/lyra/commit/c55ecaf6fa4c5f410ffcfb1f70483374d0b439ac))
* Tighten spatial models ([7b8131a](https://github.com/RodolfoFigueroa/lyra/commit/7b8131af9e4b654f53474596f24a0ffa44aebb19))
* Update app to use new routes ([2f32a07](https://github.com/RodolfoFigueroa/lyra/commit/2f32a0746199bff304a4feb42622b6c00a05cd37))
* Update job response handling ([5fad578](https://github.com/RodolfoFigueroa/lyra/commit/5fad578dcf267eb41a8ea62dd6fd1c3ee029e147))
* Validation ([34a2a3b](https://github.com/RodolfoFigueroa/lyra/commit/34a2a3b560b83d46d11446e90c0763d17a0100f6))


### Bug Fixes

* Actually pass timeout to clients ([2514186](https://github.com/RodolfoFigueroa/lyra/commit/251418627ffc58a5b0d03e9448cb53ae3c95cf5f))
* Add default worker timeout ([bbe4a03](https://github.com/RodolfoFigueroa/lyra/commit/bbe4a031ff2e6099d665bb13c3cbc885276b413d))
* Add missing docstrings ([aa39841](https://github.com/RodolfoFigueroa/lyra/commit/aa398415770add15408eab52fda1017a32779f2f))
* Broaden plugin error handling ([914fc9e](https://github.com/RodolfoFigueroa/lyra/commit/914fc9e19102f304badf08ce8a795b0859f7af71))
* Fix bundled dist priority ([da2941b](https://github.com/RodolfoFigueroa/lyra/commit/da2941bf65f41b78f7c3afe32e5e0ed4db4295c3))
* Fix docs CSS loading ([9e9c1a3](https://github.com/RodolfoFigueroa/lyra/commit/9e9c1a34a64cc2fe0658f1ca7eb05329e41f4b03))
* Fix exported symbols ([45ae2b7](https://github.com/RodolfoFigueroa/lyra/commit/45ae2b74394d1b7b9c02835555220d272a64dbd0))
* Fix header auth forwarding ([535bd33](https://github.com/RodolfoFigueroa/lyra/commit/535bd33b45eea075bc70eb15d09fed5c03eb5064))
* Fix missing bbox crs ([80ce413](https://github.com/RodolfoFigueroa/lyra/commit/80ce413fba95ac0b6169c1614538f00fc665395f))
* Fix missing CLI documentation ([8e39843](https://github.com/RodolfoFigueroa/lyra/commit/8e39843669ab7c79aee1f62c089fa17fe592ab85))
* Fix NaN serialization ([ef6ac84](https://github.com/RodolfoFigueroa/lyra/commit/ef6ac84298a0e90942ea431dee6363c74ac7af2b))
* Fix Pandas protocols ([26fbeac](https://github.com/RodolfoFigueroa/lyra/commit/26fbeacd0a7ed426191964eb019f6ddc7d6d6ec6))
* Fix redis connection timeouts ([f7099eb](https://github.com/RodolfoFigueroa/lyra/commit/f7099eba6f1bbf28de42dacb589f592ed568edf6))
* Fix SDK CI integration ([53ac1b5](https://github.com/RodolfoFigueroa/lyra/commit/53ac1b5abb13c906f274d410360a9c6808d5962b))
* Fix SDK encoding issues in Windows ([efda45d](https://github.com/RodolfoFigueroa/lyra/commit/efda45da9c57131bb9173069652b243c34ea297d))
* Fix slow TUI updates ([5e7b046](https://github.com/RodolfoFigueroa/lyra/commit/5e7b0461845dff0ca7269140f3bbed45bfba20f2))
* Fix some node warnings ([ccbc520](https://github.com/RodolfoFigueroa/lyra/commit/ccbc520d6c8695a62f1e5599c0d2271c7c38290e))
* Fix some TUI issues ([c0e7891](https://github.com/RodolfoFigueroa/lyra/commit/c0e78917e768feaafa045631383c4c1c09c26a80))
* Fix underspecified MCP contract ([6fd8798](https://github.com/RodolfoFigueroa/lyra/commit/6fd8798c71e332ccbe8638632940928b3c9b7994))
* Fix uvicorn websocket dependency ([46e039d](https://github.com/RodolfoFigueroa/lyra/commit/46e039d10e3f31aeabb35fb4731200ed865fbd4c))
* Fix worker crash detection ([4c06d23](https://github.com/RodolfoFigueroa/lyra/commit/4c06d2354f84d67f15215ac67e0ff8d9b47099bc))
* Fix wrong column used in index ([1669dc0](https://github.com/RodolfoFigueroa/lyra/commit/1669dc075ad2d2ba2672563ebc12f30889ae7a4e))
* Fix wrong generated SDK ([2ac7509](https://github.com/RodolfoFigueroa/lyra/commit/2ac7509794d1096532592adcd71e03179ad49872))
* Fix wrong types in dispatcher ([53be2dd](https://github.com/RodolfoFigueroa/lyra/commit/53be2dd692a148999d846b3b055f37fe6af5f1e3))
* Improve exception handling ([6465565](https://github.com/RodolfoFigueroa/lyra/commit/646556562d94e56e8fb37a3b45af51c98609ed36))
* Misc. image build fixes ([c5bcb42](https://github.com/RodolfoFigueroa/lyra/commit/c5bcb42c24f5bf11a561ef18355b1dc9bad4ff88))
* Prevent numpy float from getting passed into query ([2ec668e](https://github.com/RodolfoFigueroa/lyra/commit/2ec668e515e508d9072e3c5b112f1d027f2581f4))
* Remove obsolete package ([722a3b6](https://github.com/RodolfoFigueroa/lyra/commit/722a3b69f7bd729281eab15b569b9871764682c8))
* Remove stale workflow ([5598cf0](https://github.com/RodolfoFigueroa/lyra/commit/5598cf0f05cdd2c9f393e572059b3454ce6bda5f))
* Remove stale ws config ([5373501](https://github.com/RodolfoFigueroa/lyra/commit/5373501f6b1c95d3f009a57ad43dc337d71584bf))
* Remove ungrouped column ([8cb35b9](https://github.com/RodolfoFigueroa/lyra/commit/8cb35b9ad80c966b3d50a817836054e02edd3bd9))
* Remove unused col ([f9da8ef](https://github.com/RodolfoFigueroa/lyra/commit/f9da8ef44627b225025d5f791164e4ffeb7074a7))


### Documentation

* **agents:** document the hardened agent workflow ([82800b1](https://github.com/RodolfoFigueroa/lyra/commit/82800b1bcac02a43058c8b8a49975139f0bc2460))

## [0.18.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.18.0...lyra-v0.18.1) (2026-07-28)


### Bug Fixes

* Fix Pandas protocols ([26fbeac](https://github.com/RodolfoFigueroa/lyra/commit/26fbeacd0a7ed426191964eb019f6ddc7d6d6ec6))

## [0.18.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.17.0...lyra-v0.18.0) (2026-07-21)


### Features

* Add astro docs ([3645d58](https://github.com/RodolfoFigueroa/lyra/commit/3645d586f5531e398561ad73c9dd4859a2cd6fdb))
* Add atomic config functions ([1a7b772](https://github.com/RodolfoFigueroa/lyra/commit/1a7b772e1536a29d8a1bbac5a44f74e068ce35fa))
* Add dynamic API generation ([e39bca5](https://github.com/RodolfoFigueroa/lyra/commit/e39bca591cfac29d6cf5bee1055c2d78f29eab68))
* Add flag to strip boilerplate from metric type info ([7806e48](https://github.com/RodolfoFigueroa/lyra/commit/7806e48837e2d512688af99f9eaa9616a601399f))
* Add fractional area metrics ([fb4277b](https://github.com/RodolfoFigueroa/lyra/commit/fb4277b236ae00d6ff4c4381f4bffbd68d28300c))
* Add initial plugin seeding ([da1a89a](https://github.com/RodolfoFigueroa/lyra/commit/da1a89a7e8a4df791e0787bafdfb1f11bd49d533))
* Add inspection cache ([2d9f2b6](https://github.com/RodolfoFigueroa/lyra/commit/2d9f2b6c470629f84ebd8e207d9a850b37549d90))
* Add interactive endpoints to TUI ([d6f7199](https://github.com/RodolfoFigueroa/lyra/commit/d6f71995e510068070131c344d655fa3cc38c2ac))
* Add job operation compatibility ([394ed33](https://github.com/RodolfoFigueroa/lyra/commit/394ed3363b3ab82bd7b5f405fb005a678b075167))
* Add list metrics MCP endpoint. Improve other endpoints definition ([3f7949c](https://github.com/RodolfoFigueroa/lyra/commit/3f7949c6594b0d8c7fe33c69361089bbd7c57187))
* Add metric discovery ([65e1e9c](https://github.com/RodolfoFigueroa/lyra/commit/65e1e9c450a7b2645c019c093fb06d47b4bd42dd))
* Add missing docstrings and misc. lint fixes ([2cd9b2b](https://github.com/RodolfoFigueroa/lyra/commit/2cd9b2bf8c91ffaaa146c9e081a741b59215b9b0))
* Add observability API routes ([83b1a23](https://github.com/RodolfoFigueroa/lyra/commit/83b1a2336af3216d175f3814f63fd0d688255ce5))
* Add phase 5 ([6215f95](https://github.com/RodolfoFigueroa/lyra/commit/6215f95f145d81de25ccadec64f59284df177513))
* Add plugin state runtime ([7a8d21b](https://github.com/RodolfoFigueroa/lyra/commit/7a8d21be888b7847b96dfabb95aad1fec617e9b9))
* Add pre-commit integration ([d1b366c](https://github.com/RodolfoFigueroa/lyra/commit/d1b366ce2484f2f3f1e65e24fe9361076cbf0eda))
* Add read-only features to TUI ([31da0eb](https://github.com/RodolfoFigueroa/lyra/commit/31da0eb4fe5fafe86b6548a61681a736f4bafc4a))
* Add support for batched columns ([c9098f2](https://github.com/RodolfoFigueroa/lyra/commit/c9098f2ee13ef90e2f8fbd905343a296499e2952))
* Add support for naming batched columns ([8116f7c](https://github.com/RodolfoFigueroa/lyra/commit/8116f7c340e5041b5b1685f50ee677b34555c092))
* Augment admin routes for config ([497f780](https://github.com/RodolfoFigueroa/lyra/commit/497f78076edd9e68bfc213900b94faf85c66fce5))
* Augment TUI feats ([eb1834e](https://github.com/RodolfoFigueroa/lyra/commit/eb1834eca053029e577bebb33b3a0f0f6947755d))
* **auth:** enforce the agent API boundary ([bd80c9b](https://github.com/RodolfoFigueroa/lyra/commit/bd80c9bc1f6110d9087759aefc8a21e05e5049dc))
* **auth:** rate-limit agent job submissions ([b5dd36a](https://github.com/RodolfoFigueroa/lyra/commit/b5dd36a02a1bc7f7c0bf59214c1e39f804533018))
* Centralize config ([ecc5d98](https://github.com/RodolfoFigueroa/lyra/commit/ecc5d98b35ab64888caa1db6b9239b2c6216bae9))
* Centralize job event handling ([0dd9ece](https://github.com/RodolfoFigueroa/lyra/commit/0dd9ecef298504af47547a84450595b4c44f429a))
* Centralize methods and contracts under SDK ([def5f91](https://github.com/RodolfoFigueroa/lyra/commit/def5f91f1f6ea2d58ffde87963a66224f8a4be89))
* Centralize plugin mutation actions ([5273dcc](https://github.com/RodolfoFigueroa/lyra/commit/5273dcc5855331c05e92924a188a31694699b535))
* Centralize release pipeline ([0eed021](https://github.com/RodolfoFigueroa/lyra/commit/0eed0216427bc4b8a0413ad0783e68e8fb46cd11))
* Change metric schema ([f246346](https://github.com/RodolfoFigueroa/lyra/commit/f246346c9363d9de88f28f198f54645f79dc96c1))
* Couple DB with worker state ([4dbcaa8](https://github.com/RodolfoFigueroa/lyra/commit/4dbcaa87e1361fbed970be9a59e300902dce28a3))
* Couple MCP server with app dist ([1b413d9](https://github.com/RodolfoFigueroa/lyra/commit/1b413d94233dc8e8e89142ae4cf4ed310ae4f82f))
* Decouple admin and consumer clients ([09d7521](https://github.com/RodolfoFigueroa/lyra/commit/09d7521553822a6048c51b9a0dcdd6b123291d72))
* Derive metric schema from function definitions ([348be93](https://github.com/RodolfoFigueroa/lyra/commit/348be932511f5d62086484c2433c48440e230850))
* Expose more models in the SDK ([413e185](https://github.com/RodolfoFigueroa/lyra/commit/413e185d88c85bc3cdd7709075a4185097732136))
* Implement background status cache ([bdcf5ad](https://github.com/RodolfoFigueroa/lyra/commit/bdcf5ad35f45c6b9e4f04bceb7db33b080b99f41))
* Implement first step of migration plan ([b8d7bb2](https://github.com/RodolfoFigueroa/lyra/commit/b8d7bb270b6fc1fb1765ad5ba8a8c832245dcc73))
* Implement second migration step ([41042c9](https://github.com/RodolfoFigueroa/lyra/commit/41042c9231757701cd9aa7ffa7d2d3340a77d6ff))
* Implement stage 3 ([8161df0](https://github.com/RodolfoFigueroa/lyra/commit/8161df062ffad0c4fde6af4df66175a43feb2cfd))
* Implement step 1 of v3 schema ([f49326c](https://github.com/RodolfoFigueroa/lyra/commit/f49326c885a27db8acd3082abac8068563a6c7b0))
* Implement step 1 of worker migration ([a605f60](https://github.com/RodolfoFigueroa/lyra/commit/a605f60f5c863d08696b78438879bba1d2b8870e))
* Implement step 2 of migration ([1b2950b](https://github.com/RodolfoFigueroa/lyra/commit/1b2950b62f03f2eb502fbbb2ba17d897496e3f79))
* Implement step 3 of migration ([1035069](https://github.com/RodolfoFigueroa/lyra/commit/1035069b3eadb9ad1bb4151b5c30d33cd2cba7ff))
* Implement step 4 ([e23b43b](https://github.com/RodolfoFigueroa/lyra/commit/e23b43b5e83c258e9e4d2edecc408302a46db044))
* Implement step 5 ([3168cd9](https://github.com/RodolfoFigueroa/lyra/commit/3168cd9b71b1ef8a928f5edb9b999c593a9bd97f))
* Improve config atomicity ([d63237f](https://github.com/RodolfoFigueroa/lyra/commit/d63237f8f7aab19175a928a06152029e480a8b0c))
* Improve database connection handling ([2336e6b](https://github.com/RodolfoFigueroa/lyra/commit/2336e6b6bcc9f6ffbf4cec6f6cf8926a53040615))
* Improve docs ([85046ef](https://github.com/RodolfoFigueroa/lyra/commit/85046ef562bbceda7eaf250f4e001bb4c554dc3d))
* Improve docs ([b30eb19](https://github.com/RodolfoFigueroa/lyra/commit/b30eb19012b3a160291e7f01fb2cff160a703d59))
* Improve documentation ([30df982](https://github.com/RodolfoFigueroa/lyra/commit/30df982fc747d598f3dd328221358a4c5af00fb3))
* Improve SDK and data endpoints ([0dcecd8](https://github.com/RodolfoFigueroa/lyra/commit/0dcecd8b596b042ef732a2ad30ede37ba21bd246))
* Improve serialization methods ([4a79649](https://github.com/RodolfoFigueroa/lyra/commit/4a79649b07018998735711f24b3d82ecc0ff40b9))
* Improve worker names ([d95c5e1](https://github.com/RodolfoFigueroa/lyra/commit/d95c5e166b25c06d6c8adb0b9d8cd3148c859c55))
* **jobs:** deduplicate idempotent submissions ([db6c422](https://github.com/RodolfoFigueroa/lyra/commit/db6c42261afc0bfa375d03f942b402d84294b1d0))
* **jobs:** persist immutable run provenance ([f00215c](https://github.com/RodolfoFigueroa/lyra/commit/f00215c78481048b06e615c893703178d368c9d9))
* Make location arg mandatory ([dad96f9](https://github.com/RodolfoFigueroa/lyra/commit/dad96f96691b512d9d8c4d2d7cba4a30cd38532c))
* **mcp:** add agent discovery utilities ([f50506b](https://github.com/RodolfoFigueroa/lyra/commit/f50506b6827845d18768b22c251e92c9a45afd5a))
* Move queue config from manifest to core ([f397f04](https://github.com/RodolfoFigueroa/lyra/commit/f397f045d6e6b1d40c759ee92ec0b8126b27695e))
* Move repo config and delete routes ([56d0fc2](https://github.com/RodolfoFigueroa/lyra/commit/56d0fc2c94ea04cb13da661f5561a1349fd817b8))
* Narrow accepted metric outputs ([3fda96c](https://github.com/RodolfoFigueroa/lyra/commit/3fda96c636b07a9d5720f097cacb9088f0a60f6f))
* Narrow user-supplied arg hints ([33f869b](https://github.com/RodolfoFigueroa/lyra/commit/33f869b479f7415cc53fb238313a1d9c9743dcf9))
* Offload config setting ([90e88eb](https://github.com/RodolfoFigueroa/lyra/commit/90e88eb8f20518b9f995a2bddc27c43f931edbcd))
* Offload input description to decorator ([ad1ebf9](https://github.com/RodolfoFigueroa/lyra/commit/ad1ebf9058d9aa5cfb5cb64cb8fc88628fef891c))
* Overhaul MCP into a more understandable version ([2e72902](https://github.com/RodolfoFigueroa/lyra/commit/2e72902f637f931adf29dc5545eb85882920a8ea))
* Refactor some routes ([d24b98b](https://github.com/RodolfoFigueroa/lyra/commit/d24b98b602cc3c800a28a8599e94b9867416c412))
* Refactor types and tighten assertions ([7d6264f](https://github.com/RodolfoFigueroa/lyra/commit/7d6264fb31b8fbcc16dff060f46f32d4cf7a59bc))
* Remove obsolete routes ([0e65c6c](https://github.com/RodolfoFigueroa/lyra/commit/0e65c6c0f4e7e0a6bf0eabb8e97c2875a45b04cc))
* Reorg routes ([1369ee6](https://github.com/RodolfoFigueroa/lyra/commit/1369ee6a55a7cd28a5e2d5c591a6cf0f50c3f838))
* **results:** expose reproducible result descriptors ([c68150f](https://github.com/RodolfoFigueroa/lyra/commit/c68150fd3664ead0f72be27f3ead76c732ffdcb7))
* **results:** return authenticated absolute downloads ([de9d241](https://github.com/RodolfoFigueroa/lyra/commit/de9d241e9c6df7eb87374b4a8fe9610b13d41848))
* Revamp documentation ([3877563](https://github.com/RodolfoFigueroa/lyra/commit/3877563a93c07d9c12cdfb0c051decd694c4ca24))
* Scaffold TUI package ([524c672](https://github.com/RodolfoFigueroa/lyra/commit/524c672670c452f5fa97fe908c61e268c3ab9bc9))
* Slim down docker image ([4cab9d0](https://github.com/RodolfoFigueroa/lyra/commit/4cab9d079696c47c6aad36a629571315c0cd5211))
* Start centralizing config ([e862b00](https://github.com/RodolfoFigueroa/lyra/commit/e862b006961b53d5b77ffe3c437276212d46e1b1))
* Start implementation for local plugin state loading ([46da5d8](https://github.com/RodolfoFigueroa/lyra/commit/46da5d89c013b542c5a6a6ee430a41ce05492bf1))
* Structure metrics endpoint response ([57a6810](https://github.com/RodolfoFigueroa/lyra/commit/57a6810e19d7dded33ee06a9a2c2996e472bcddf))
* Support local plugins ([8586b92](https://github.com/RodolfoFigueroa/lyra/commit/8586b92c9910179df1ea2fa2c5a9502b1ea5eede))
* Test Redis connection ([c55ecaf](https://github.com/RodolfoFigueroa/lyra/commit/c55ecaf6fa4c5f410ffcfb1f70483374d0b439ac))
* Tighten spatial models ([7b8131a](https://github.com/RodolfoFigueroa/lyra/commit/7b8131af9e4b654f53474596f24a0ffa44aebb19))
* Update app to use new routes ([2f32a07](https://github.com/RodolfoFigueroa/lyra/commit/2f32a0746199bff304a4feb42622b6c00a05cd37))
* Update job response handling ([5fad578](https://github.com/RodolfoFigueroa/lyra/commit/5fad578dcf267eb41a8ea62dd6fd1c3ee029e147))
* Validation ([34a2a3b](https://github.com/RodolfoFigueroa/lyra/commit/34a2a3b560b83d46d11446e90c0763d17a0100f6))


### Bug Fixes

* Actually pass timeout to clients ([2514186](https://github.com/RodolfoFigueroa/lyra/commit/251418627ffc58a5b0d03e9448cb53ae3c95cf5f))
* Add default worker timeout ([bbe4a03](https://github.com/RodolfoFigueroa/lyra/commit/bbe4a031ff2e6099d665bb13c3cbc885276b413d))
* Add missing docstrings ([aa39841](https://github.com/RodolfoFigueroa/lyra/commit/aa398415770add15408eab52fda1017a32779f2f))
* Broaden plugin error handling ([914fc9e](https://github.com/RodolfoFigueroa/lyra/commit/914fc9e19102f304badf08ce8a795b0859f7af71))
* Fix bundled dist priority ([da2941b](https://github.com/RodolfoFigueroa/lyra/commit/da2941bf65f41b78f7c3afe32e5e0ed4db4295c3))
* Fix docs CSS loading ([9e9c1a3](https://github.com/RodolfoFigueroa/lyra/commit/9e9c1a34a64cc2fe0658f1ca7eb05329e41f4b03))
* Fix exported symbols ([45ae2b7](https://github.com/RodolfoFigueroa/lyra/commit/45ae2b74394d1b7b9c02835555220d272a64dbd0))
* Fix header auth forwarding ([535bd33](https://github.com/RodolfoFigueroa/lyra/commit/535bd33b45eea075bc70eb15d09fed5c03eb5064))
* Fix missing bbox crs ([80ce413](https://github.com/RodolfoFigueroa/lyra/commit/80ce413fba95ac0b6169c1614538f00fc665395f))
* Fix missing CLI documentation ([8e39843](https://github.com/RodolfoFigueroa/lyra/commit/8e39843669ab7c79aee1f62c089fa17fe592ab85))
* Fix NaN serialization ([ef6ac84](https://github.com/RodolfoFigueroa/lyra/commit/ef6ac84298a0e90942ea431dee6363c74ac7af2b))
* Fix redis connection timeouts ([f7099eb](https://github.com/RodolfoFigueroa/lyra/commit/f7099eba6f1bbf28de42dacb589f592ed568edf6))
* Fix SDK CI integration ([53ac1b5](https://github.com/RodolfoFigueroa/lyra/commit/53ac1b5abb13c906f274d410360a9c6808d5962b))
* Fix SDK encoding issues in Windows ([efda45d](https://github.com/RodolfoFigueroa/lyra/commit/efda45da9c57131bb9173069652b243c34ea297d))
* Fix slow TUI updates ([5e7b046](https://github.com/RodolfoFigueroa/lyra/commit/5e7b0461845dff0ca7269140f3bbed45bfba20f2))
* Fix some node warnings ([ccbc520](https://github.com/RodolfoFigueroa/lyra/commit/ccbc520d6c8695a62f1e5599c0d2271c7c38290e))
* Fix some TUI issues ([c0e7891](https://github.com/RodolfoFigueroa/lyra/commit/c0e78917e768feaafa045631383c4c1c09c26a80))
* Fix underspecified MCP contract ([6fd8798](https://github.com/RodolfoFigueroa/lyra/commit/6fd8798c71e332ccbe8638632940928b3c9b7994))
* Fix uvicorn websocket dependency ([46e039d](https://github.com/RodolfoFigueroa/lyra/commit/46e039d10e3f31aeabb35fb4731200ed865fbd4c))
* Fix worker crash detection ([4c06d23](https://github.com/RodolfoFigueroa/lyra/commit/4c06d2354f84d67f15215ac67e0ff8d9b47099bc))
* Fix wrong column used in index ([1669dc0](https://github.com/RodolfoFigueroa/lyra/commit/1669dc075ad2d2ba2672563ebc12f30889ae7a4e))
* Fix wrong generated SDK ([2ac7509](https://github.com/RodolfoFigueroa/lyra/commit/2ac7509794d1096532592adcd71e03179ad49872))
* Fix wrong types in dispatcher ([53be2dd](https://github.com/RodolfoFigueroa/lyra/commit/53be2dd692a148999d846b3b055f37fe6af5f1e3))
* Improve exception handling ([6465565](https://github.com/RodolfoFigueroa/lyra/commit/646556562d94e56e8fb37a3b45af51c98609ed36))
* Misc. image build fixes ([c5bcb42](https://github.com/RodolfoFigueroa/lyra/commit/c5bcb42c24f5bf11a561ef18355b1dc9bad4ff88))
* Prevent numpy float from getting passed into query ([2ec668e](https://github.com/RodolfoFigueroa/lyra/commit/2ec668e515e508d9072e3c5b112f1d027f2581f4))
* Remove obsolete package ([722a3b6](https://github.com/RodolfoFigueroa/lyra/commit/722a3b69f7bd729281eab15b569b9871764682c8))
* Remove stale workflow ([5598cf0](https://github.com/RodolfoFigueroa/lyra/commit/5598cf0f05cdd2c9f393e572059b3454ce6bda5f))
* Remove stale ws config ([5373501](https://github.com/RodolfoFigueroa/lyra/commit/5373501f6b1c95d3f009a57ad43dc337d71584bf))
* Remove ungrouped column ([8cb35b9](https://github.com/RodolfoFigueroa/lyra/commit/8cb35b9ad80c966b3d50a817836054e02edd3bd9))
* Remove unused col ([f9da8ef](https://github.com/RodolfoFigueroa/lyra/commit/f9da8ef44627b225025d5f791164e4ffeb7074a7))


### Documentation

* **agents:** document the hardened agent workflow ([82800b1](https://github.com/RodolfoFigueroa/lyra/commit/82800b1bcac02a43058c8b8a49975139f0bc2460))

## [0.17.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.16.0...lyra-v0.17.0) (2026-07-21)


### Features

* Add missing docstrings and misc. lint fixes ([2cd9b2b](https://github.com/RodolfoFigueroa/lyra/commit/2cd9b2bf8c91ffaaa146c9e081a741b59215b9b0))

## [0.16.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.15.0...lyra-v0.16.0) (2026-07-21)


### Features

* Decouple admin and consumer clients ([09d7521](https://github.com/RodolfoFigueroa/lyra/commit/09d7521553822a6048c51b9a0dcdd6b123291d72))

## [0.15.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-v0.14.1...lyra-v0.15.0) (2026-07-21)


### Features

* Centralize release pipeline ([0eed021](https://github.com/RodolfoFigueroa/lyra/commit/0eed0216427bc4b8a0413ad0783e68e8fb46cd11))

## [0.14.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.14.0...lyra-app-v0.14.1) (2026-07-21)


### Bug Fixes

* Fix missing CLI documentation ([8e39843](https://github.com/RodolfoFigueroa/lyra/commit/8e39843669ab7c79aee1f62c089fa17fe592ab85))

## [0.14.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.13.2...lyra-app-v0.14.0) (2026-07-21)


### Features

* Add dynamic API generation ([e39bca5](https://github.com/RodolfoFigueroa/lyra/commit/e39bca591cfac29d6cf5bee1055c2d78f29eab68))

## [0.13.2](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.13.1...lyra-app-v0.13.2) (2026-07-21)


### Bug Fixes

* Misc. image build fixes ([c5bcb42](https://github.com/RodolfoFigueroa/lyra/commit/c5bcb42c24f5bf11a561ef18355b1dc9bad4ff88))

## [0.13.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.13.0...lyra-app-v0.13.1) (2026-07-21)


### Bug Fixes

* Add missing docstrings ([aa39841](https://github.com/RodolfoFigueroa/lyra/commit/aa398415770add15408eab52fda1017a32779f2f))

## [0.13.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.12.0...lyra-app-v0.13.0) (2026-07-21)


### Features

* Centralize job event handling ([0dd9ece](https://github.com/RodolfoFigueroa/lyra/commit/0dd9ecef298504af47547a84450595b4c44f429a))


### Bug Fixes

* Fix worker crash detection ([4c06d23](https://github.com/RodolfoFigueroa/lyra/commit/4c06d2354f84d67f15215ac67e0ff8d9b47099bc))

## [0.12.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.11.0...lyra-app-v0.12.0) (2026-07-21)


### Features

* Add pre-commit integration ([d1b366c](https://github.com/RodolfoFigueroa/lyra/commit/d1b366ce2484f2f3f1e65e24fe9361076cbf0eda))

## [0.11.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.10.0...lyra-app-v0.11.0) (2026-07-21)


### Features

* Change metric schema ([f246346](https://github.com/RodolfoFigueroa/lyra/commit/f246346c9363d9de88f28f198f54645f79dc96c1))


### Bug Fixes

* Fix some node warnings ([ccbc520](https://github.com/RodolfoFigueroa/lyra/commit/ccbc520d6c8695a62f1e5599c0d2271c7c38290e))

## [0.10.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.9.0...lyra-app-v0.10.0) (2026-07-21)


### Features

* Couple DB with worker state ([4dbcaa8](https://github.com/RodolfoFigueroa/lyra/commit/4dbcaa87e1361fbed970be9a59e300902dce28a3))

## [0.9.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.8.0...lyra-app-v0.9.0) (2026-07-21)


### Features

* Offload input description to decorator ([ad1ebf9](https://github.com/RodolfoFigueroa/lyra/commit/ad1ebf9058d9aa5cfb5cb64cb8fc88628fef891c))
* Refactor types and tighten assertions ([7d6264f](https://github.com/RodolfoFigueroa/lyra/commit/7d6264fb31b8fbcc16dff060f46f32d4cf7a59bc))

## [0.8.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.7.0...lyra-app-v0.8.0) (2026-07-20)


### Features

* Revamp documentation ([3877563](https://github.com/RodolfoFigueroa/lyra/commit/3877563a93c07d9c12cdfb0c051decd694c4ca24))

## [0.7.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.6.0...lyra-app-v0.7.0) (2026-07-20)


### Features

* Narrow user-supplied arg hints ([33f869b](https://github.com/RodolfoFigueroa/lyra/commit/33f869b479f7415cc53fb238313a1d9c9743dcf9))

## [0.6.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.5.0...lyra-app-v0.6.0) (2026-07-20)


### Features

* Derive metric schema from function definitions ([348be93](https://github.com/RodolfoFigueroa/lyra/commit/348be932511f5d62086484c2433c48440e230850))

## [0.5.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.4.1...lyra-app-v0.5.0) (2026-07-20)


### Features

* Add fractional area metrics ([fb4277b](https://github.com/RodolfoFigueroa/lyra/commit/fb4277b236ae00d6ff4c4381f4bffbd68d28300c))


### Bug Fixes

* Fix bundled dist priority ([da2941b](https://github.com/RodolfoFigueroa/lyra/commit/da2941bf65f41b78f7c3afe32e5e0ed4db4295c3))

## [0.4.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.4.0...lyra-app-v0.4.1) (2026-07-20)


### Bug Fixes

* Fix underspecified MCP contract ([6fd8798](https://github.com/RodolfoFigueroa/lyra/commit/6fd8798c71e332ccbe8638632940928b3c9b7994))

## [0.4.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.3.0...lyra-app-v0.4.0) (2026-07-20)


### Features

* Improve database connection handling ([2336e6b](https://github.com/RodolfoFigueroa/lyra/commit/2336e6b6bcc9f6ffbf4cec6f6cf8926a53040615))


### Bug Fixes

* Fix wrong generated SDK ([2ac7509](https://github.com/RodolfoFigueroa/lyra/commit/2ac7509794d1096532592adcd71e03179ad49872))

## [0.3.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.2.1...lyra-app-v0.3.0) (2026-07-20)


### Features

* Couple MCP server with app dist ([1b413d9](https://github.com/RodolfoFigueroa/lyra/commit/1b413d94233dc8e8e89142ae4cf4ed310ae4f82f))

## [0.2.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.2.0...lyra-app-v0.2.1) (2026-07-20)


### Bug Fixes

* Fix header auth forwarding ([535bd33](https://github.com/RodolfoFigueroa/lyra/commit/535bd33b45eea075bc70eb15d09fed5c03eb5064))

## [0.2.0](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.1.1...lyra-app-v0.2.0) (2026-07-19)


### Features

* Add initial plugin seeding ([da1a89a](https://github.com/RodolfoFigueroa/lyra/commit/da1a89a7e8a4df791e0787bafdfb1f11bd49d533))

## [0.1.1](https://github.com/RodolfoFigueroa/lyra/compare/lyra-app-v0.1.0...lyra-app-v0.1.1) (2026-07-18)


### Bug Fixes

* Fix SDK CI integration ([53ac1b5](https://github.com/RodolfoFigueroa/lyra/commit/53ac1b5abb13c906f274d410360a9c6808d5962b))

## 0.1.0 (2026-07-18)


### Features

* Add astro docs ([3645d58](https://github.com/RodolfoFigueroa/lyra/commit/3645d586f5531e398561ad73c9dd4859a2cd6fdb))
* Add atomic config functions ([1a7b772](https://github.com/RodolfoFigueroa/lyra/commit/1a7b772e1536a29d8a1bbac5a44f74e068ce35fa))
* Add flag to strip boilerplate from metric type info ([7806e48](https://github.com/RodolfoFigueroa/lyra/commit/7806e48837e2d512688af99f9eaa9616a601399f))
* Add inspection cache ([2d9f2b6](https://github.com/RodolfoFigueroa/lyra/commit/2d9f2b6c470629f84ebd8e207d9a850b37549d90))
* Add interactive endpoints to TUI ([d6f7199](https://github.com/RodolfoFigueroa/lyra/commit/d6f71995e510068070131c344d655fa3cc38c2ac))
* Add job operation compatibility ([394ed33](https://github.com/RodolfoFigueroa/lyra/commit/394ed3363b3ab82bd7b5f405fb005a678b075167))
* Add list metrics MCP endpoint. Improve other endpoints definition ([3f7949c](https://github.com/RodolfoFigueroa/lyra/commit/3f7949c6594b0d8c7fe33c69361089bbd7c57187))
* Add metric discovery ([65e1e9c](https://github.com/RodolfoFigueroa/lyra/commit/65e1e9c450a7b2645c019c093fb06d47b4bd42dd))
* Add observability API routes ([83b1a23](https://github.com/RodolfoFigueroa/lyra/commit/83b1a2336af3216d175f3814f63fd0d688255ce5))
* Add phase 5 ([6215f95](https://github.com/RodolfoFigueroa/lyra/commit/6215f95f145d81de25ccadec64f59284df177513))
* Add plugin state runtime ([7a8d21b](https://github.com/RodolfoFigueroa/lyra/commit/7a8d21be888b7847b96dfabb95aad1fec617e9b9))
* Add read-only features to TUI ([31da0eb](https://github.com/RodolfoFigueroa/lyra/commit/31da0eb4fe5fafe86b6548a61681a736f4bafc4a))
* Add support for batched columns ([c9098f2](https://github.com/RodolfoFigueroa/lyra/commit/c9098f2ee13ef90e2f8fbd905343a296499e2952))
* Add support for naming batched columns ([8116f7c](https://github.com/RodolfoFigueroa/lyra/commit/8116f7c340e5041b5b1685f50ee677b34555c092))
* Augment admin routes for config ([497f780](https://github.com/RodolfoFigueroa/lyra/commit/497f78076edd9e68bfc213900b94faf85c66fce5))
* Augment TUI feats ([eb1834e](https://github.com/RodolfoFigueroa/lyra/commit/eb1834eca053029e577bebb33b3a0f0f6947755d))
* **auth:** enforce the agent API boundary ([bd80c9b](https://github.com/RodolfoFigueroa/lyra/commit/bd80c9bc1f6110d9087759aefc8a21e05e5049dc))
* **auth:** rate-limit agent job submissions ([b5dd36a](https://github.com/RodolfoFigueroa/lyra/commit/b5dd36a02a1bc7f7c0bf59214c1e39f804533018))
* Centralize config ([ecc5d98](https://github.com/RodolfoFigueroa/lyra/commit/ecc5d98b35ab64888caa1db6b9239b2c6216bae9))
* Centralize methods and contracts under SDK ([def5f91](https://github.com/RodolfoFigueroa/lyra/commit/def5f91f1f6ea2d58ffde87963a66224f8a4be89))
* Centralize plugin mutation actions ([5273dcc](https://github.com/RodolfoFigueroa/lyra/commit/5273dcc5855331c05e92924a188a31694699b535))
* Expose more models in the SDK ([413e185](https://github.com/RodolfoFigueroa/lyra/commit/413e185d88c85bc3cdd7709075a4185097732136))
* Implement background status cache ([bdcf5ad](https://github.com/RodolfoFigueroa/lyra/commit/bdcf5ad35f45c6b9e4f04bceb7db33b080b99f41))
* Implement first step of migration plan ([b8d7bb2](https://github.com/RodolfoFigueroa/lyra/commit/b8d7bb270b6fc1fb1765ad5ba8a8c832245dcc73))
* Implement second migration step ([41042c9](https://github.com/RodolfoFigueroa/lyra/commit/41042c9231757701cd9aa7ffa7d2d3340a77d6ff))
* Implement stage 3 ([8161df0](https://github.com/RodolfoFigueroa/lyra/commit/8161df062ffad0c4fde6af4df66175a43feb2cfd))
* Implement step 1 of v3 schema ([f49326c](https://github.com/RodolfoFigueroa/lyra/commit/f49326c885a27db8acd3082abac8068563a6c7b0))
* Implement step 1 of worker migration ([a605f60](https://github.com/RodolfoFigueroa/lyra/commit/a605f60f5c863d08696b78438879bba1d2b8870e))
* Implement step 2 of migration ([1b2950b](https://github.com/RodolfoFigueroa/lyra/commit/1b2950b62f03f2eb502fbbb2ba17d897496e3f79))
* Implement step 3 of migration ([1035069](https://github.com/RodolfoFigueroa/lyra/commit/1035069b3eadb9ad1bb4151b5c30d33cd2cba7ff))
* Implement step 4 ([e23b43b](https://github.com/RodolfoFigueroa/lyra/commit/e23b43b5e83c258e9e4d2edecc408302a46db044))
* Implement step 5 ([3168cd9](https://github.com/RodolfoFigueroa/lyra/commit/3168cd9b71b1ef8a928f5edb9b999c593a9bd97f))
* Improve config atomicity ([d63237f](https://github.com/RodolfoFigueroa/lyra/commit/d63237f8f7aab19175a928a06152029e480a8b0c))
* Improve docs ([85046ef](https://github.com/RodolfoFigueroa/lyra/commit/85046ef562bbceda7eaf250f4e001bb4c554dc3d))
* Improve docs ([b30eb19](https://github.com/RodolfoFigueroa/lyra/commit/b30eb19012b3a160291e7f01fb2cff160a703d59))
* Improve documentation ([30df982](https://github.com/RodolfoFigueroa/lyra/commit/30df982fc747d598f3dd328221358a4c5af00fb3))
* Improve SDK and data endpoints ([0dcecd8](https://github.com/RodolfoFigueroa/lyra/commit/0dcecd8b596b042ef732a2ad30ede37ba21bd246))
* Improve serialization methods ([4a79649](https://github.com/RodolfoFigueroa/lyra/commit/4a79649b07018998735711f24b3d82ecc0ff40b9))
* Improve worker names ([d95c5e1](https://github.com/RodolfoFigueroa/lyra/commit/d95c5e166b25c06d6c8adb0b9d8cd3148c859c55))
* **jobs:** deduplicate idempotent submissions ([db6c422](https://github.com/RodolfoFigueroa/lyra/commit/db6c42261afc0bfa375d03f942b402d84294b1d0))
* **jobs:** persist immutable run provenance ([f00215c](https://github.com/RodolfoFigueroa/lyra/commit/f00215c78481048b06e615c893703178d368c9d9))
* Make location arg mandatory ([dad96f9](https://github.com/RodolfoFigueroa/lyra/commit/dad96f96691b512d9d8c4d2d7cba4a30cd38532c))
* **mcp:** add agent discovery utilities ([f50506b](https://github.com/RodolfoFigueroa/lyra/commit/f50506b6827845d18768b22c251e92c9a45afd5a))
* Move queue config from manifest to core ([f397f04](https://github.com/RodolfoFigueroa/lyra/commit/f397f045d6e6b1d40c759ee92ec0b8126b27695e))
* Move repo config and delete routes ([56d0fc2](https://github.com/RodolfoFigueroa/lyra/commit/56d0fc2c94ea04cb13da661f5561a1349fd817b8))
* Narrow accepted metric outputs ([3fda96c](https://github.com/RodolfoFigueroa/lyra/commit/3fda96c636b07a9d5720f097cacb9088f0a60f6f))
* Offload config setting ([90e88eb](https://github.com/RodolfoFigueroa/lyra/commit/90e88eb8f20518b9f995a2bddc27c43f931edbcd))
* Overhaul MCP into a more understandable version ([2e72902](https://github.com/RodolfoFigueroa/lyra/commit/2e72902f637f931adf29dc5545eb85882920a8ea))
* Refactor some routes ([d24b98b](https://github.com/RodolfoFigueroa/lyra/commit/d24b98b602cc3c800a28a8599e94b9867416c412))
* Remove obsolete routes ([0e65c6c](https://github.com/RodolfoFigueroa/lyra/commit/0e65c6c0f4e7e0a6bf0eabb8e97c2875a45b04cc))
* Reorg routes ([1369ee6](https://github.com/RodolfoFigueroa/lyra/commit/1369ee6a55a7cd28a5e2d5c591a6cf0f50c3f838))
* **results:** expose reproducible result descriptors ([c68150f](https://github.com/RodolfoFigueroa/lyra/commit/c68150fd3664ead0f72be27f3ead76c732ffdcb7))
* **results:** return authenticated absolute downloads ([de9d241](https://github.com/RodolfoFigueroa/lyra/commit/de9d241e9c6df7eb87374b4a8fe9610b13d41848))
* Scaffold TUI package ([524c672](https://github.com/RodolfoFigueroa/lyra/commit/524c672670c452f5fa97fe908c61e268c3ab9bc9))
* Slim down docker image ([4cab9d0](https://github.com/RodolfoFigueroa/lyra/commit/4cab9d079696c47c6aad36a629571315c0cd5211))
* Start centralizing config ([e862b00](https://github.com/RodolfoFigueroa/lyra/commit/e862b006961b53d5b77ffe3c437276212d46e1b1))
* Start implementation for local plugin state loading ([46da5d8](https://github.com/RodolfoFigueroa/lyra/commit/46da5d89c013b542c5a6a6ee430a41ce05492bf1))
* Structure metrics endpoint response ([57a6810](https://github.com/RodolfoFigueroa/lyra/commit/57a6810e19d7dded33ee06a9a2c2996e472bcddf))
* Support local plugins ([8586b92](https://github.com/RodolfoFigueroa/lyra/commit/8586b92c9910179df1ea2fa2c5a9502b1ea5eede))
* Test Redis connection ([c55ecaf](https://github.com/RodolfoFigueroa/lyra/commit/c55ecaf6fa4c5f410ffcfb1f70483374d0b439ac))
* Tighten spatial models ([7b8131a](https://github.com/RodolfoFigueroa/lyra/commit/7b8131af9e4b654f53474596f24a0ffa44aebb19))
* Update app to use new routes ([2f32a07](https://github.com/RodolfoFigueroa/lyra/commit/2f32a0746199bff304a4feb42622b6c00a05cd37))
* Update job response handling ([5fad578](https://github.com/RodolfoFigueroa/lyra/commit/5fad578dcf267eb41a8ea62dd6fd1c3ee029e147))
* Validation ([34a2a3b](https://github.com/RodolfoFigueroa/lyra/commit/34a2a3b560b83d46d11446e90c0763d17a0100f6))


### Bug Fixes

* Actually pass timeout to clients ([2514186](https://github.com/RodolfoFigueroa/lyra/commit/251418627ffc58a5b0d03e9448cb53ae3c95cf5f))
* Add default worker timeout ([bbe4a03](https://github.com/RodolfoFigueroa/lyra/commit/bbe4a031ff2e6099d665bb13c3cbc885276b413d))
* Broaden plugin error handling ([914fc9e](https://github.com/RodolfoFigueroa/lyra/commit/914fc9e19102f304badf08ce8a795b0859f7af71))
* Fix docs CSS loading ([9e9c1a3](https://github.com/RodolfoFigueroa/lyra/commit/9e9c1a34a64cc2fe0658f1ca7eb05329e41f4b03))
* Fix exported symbols ([45ae2b7](https://github.com/RodolfoFigueroa/lyra/commit/45ae2b74394d1b7b9c02835555220d272a64dbd0))
* Fix missing bbox crs ([80ce413](https://github.com/RodolfoFigueroa/lyra/commit/80ce413fba95ac0b6169c1614538f00fc665395f))
* Fix NaN serialization ([ef6ac84](https://github.com/RodolfoFigueroa/lyra/commit/ef6ac84298a0e90942ea431dee6363c74ac7af2b))
* Fix redis connection timeouts ([f7099eb](https://github.com/RodolfoFigueroa/lyra/commit/f7099eba6f1bbf28de42dacb589f592ed568edf6))
* Fix SDK encoding issues in Windows ([efda45d](https://github.com/RodolfoFigueroa/lyra/commit/efda45da9c57131bb9173069652b243c34ea297d))
* Fix slow TUI updates ([5e7b046](https://github.com/RodolfoFigueroa/lyra/commit/5e7b0461845dff0ca7269140f3bbed45bfba20f2))
* Fix some TUI issues ([c0e7891](https://github.com/RodolfoFigueroa/lyra/commit/c0e78917e768feaafa045631383c4c1c09c26a80))
* Fix uvicorn websocket dependency ([46e039d](https://github.com/RodolfoFigueroa/lyra/commit/46e039d10e3f31aeabb35fb4731200ed865fbd4c))
* Fix wrong column used in index ([1669dc0](https://github.com/RodolfoFigueroa/lyra/commit/1669dc075ad2d2ba2672563ebc12f30889ae7a4e))
* Fix wrong types in dispatcher ([53be2dd](https://github.com/RodolfoFigueroa/lyra/commit/53be2dd692a148999d846b3b055f37fe6af5f1e3))
* Improve exception handling ([6465565](https://github.com/RodolfoFigueroa/lyra/commit/646556562d94e56e8fb37a3b45af51c98609ed36))
* Prevent numpy float from getting passed into query ([2ec668e](https://github.com/RodolfoFigueroa/lyra/commit/2ec668e515e508d9072e3c5b112f1d027f2581f4))
* Remove obsolete package ([722a3b6](https://github.com/RodolfoFigueroa/lyra/commit/722a3b69f7bd729281eab15b569b9871764682c8))
* Remove stale workflow ([5598cf0](https://github.com/RodolfoFigueroa/lyra/commit/5598cf0f05cdd2c9f393e572059b3454ce6bda5f))
* Remove stale ws config ([5373501](https://github.com/RodolfoFigueroa/lyra/commit/5373501f6b1c95d3f009a57ad43dc337d71584bf))
* Remove ungrouped column ([8cb35b9](https://github.com/RodolfoFigueroa/lyra/commit/8cb35b9ad80c966b3d50a817836054e02edd3bd9))
* Remove unused col ([f9da8ef](https://github.com/RodolfoFigueroa/lyra/commit/f9da8ef44627b225025d5f791164e4ffeb7074a7))


### Documentation

* **agents:** document the hardened agent workflow ([82800b1](https://github.com/RodolfoFigueroa/lyra/commit/82800b1bcac02a43058c8b8a49975139f0bc2460))
