# Crossplay (alpha)
Minecraft server Overview contains separate Geyser and Java ViaVersion controls. Stop the server to change these, save, then start normally. Auto-update checks trusted Modrinth releases on every normal start, without interrupting running servers. No unsupported game/loader releases are installed. Failed updates leave the last verified compatible installation intact. Existing manual Geyser/Via installations are never automatically overwritten or removed.

* Fabric: official Geyser-Fabric, official ViaFabric (or official ViaVersion's Fabric build if ViaFabric is unavailable), required Fabric API when needed.
* Paper and Purpur (recommended plugin servers): Geyser-Spigot and ViaVersion. Spigot also supported where exact release metadata permits. Vanilla does not support either integration.
* Geyser default Bedrock port 19132 (NetherNet enabled for official compatible builds since 1237); expose TCP and UDP if required; no changes to router, firewall or online-mode. Default Java account login; Floodgate not automatically provisioned in this alpha.
* ViaVersion permits supported newer Java versions to connect to older servers. It is not a guarantee of backward compatibility (older clients on newer servers would need ViaBackwards) or modded version parity.
* Dependencies/downloads are checked against exact Minecraft/loader metadata and official SHA-512 hashes. Both controls are opt-in. Automatic startup updates are disabled when unchecked.
* Real Bedrock multiplayer and modpack interoperability have not been verified by this alpha.

HostStick prefers exact stable releases. If no compatible release exists but an alpha/beta does, the user must explicitly enable “Allow beta/alpha releases”. The 26.4.1 metadata checked on 30 December 2026 lists Geyser beta and ViaFabric alpha; 26.4 is not guaranteed. Geyser's current NetherNet transport needs both UDP (gameplay) and TCP (signaling), usually on the same port: https://geysermc.org/blog/preparing-for-nethernet/. LAN access OFF binds Geyser to localhost; modern Bedrock multiplayer on other devices requires LAN access.
