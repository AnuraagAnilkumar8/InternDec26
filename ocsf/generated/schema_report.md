# OCSF 1.10.0: unsupported, simplified and ignored schema parts

Written by `python manage.py generate_ocsf`. Do not edit by hand.

Profiles switched on: host.

## Left out

### Fields OCSF has deprecated (100)

- `app` in 1 entity (deprecated since 1.9.0): application_lifecycle
- `app_name` in 1 entity (deprecated since 1.9.0): actor
- `app_uid` in 1 entity (deprecated since 1.9.0): actor
- `cis_benchmark_result` in 1 entity (deprecated since 1.5.0): config_state
- `cis_csc` in 1 entity (deprecated since 1.5.0): security_finding
- `cmd_line` in 1 entity (deprecated since 1.9.0): job
- `comment` in 7 entities (deprecated since 1.9.0): application_security_posture_finding, compliance_finding, data_security_finding, detection_finding, iam_analysis_finding, incident_finding, vulnerability_finding
- `compliance_references` in 1 entity (deprecated since 1.5.0): compliance
- `compliance_standards` in 1 entity (deprecated since 1.5.0): compliance
- `coordinates` in 2 entities (deprecated since 1.2.0): location, unmanned_system_operating_area
- `cpu_architecture` in 1 entity (deprecated since 1.9.0): device_hw_info
- `cpu_architecture_id` in 1 entity (deprecated since 1.9.0): device_hw_info
- `cpu_bits` in 1 entity (deprecated since 1.9.0): device_hw_info
- `cpu_cores` in 1 entity (deprecated since 1.9.0): device_hw_info
- `cpu_speed` in 1 entity (deprecated since 1.9.0): device_hw_info
- `cpu_type` in 1 entity (deprecated since 1.9.0): device_hw_info
- `credential_uid` in 1 entity (deprecated since 1.6.0): user
- `cwe` in 1 entity (deprecated since 1.4.0): cve
- `cwe_uid` in 1 entity (deprecated since 1.1.0): cve
- `cwe_url` in 1 entity (deprecated since 1.1.0): cve
- `delivered_to` in 1 entity (deprecated since 1.4.0): email
- `email_uid` in 2 entities (deprecated since 1.4.0): email_file_activity, email_url_activity
- `entity_result` in 1 entity (deprecated since 1.9.0): entity_management
- `evidence` in 1 entity (deprecated since 1.1.0): security_finding
- `extension` in 1 entity (deprecated since 1.1.0): metadata
- `extension_list` in 1 entity (deprecated since 1.1.0): tls
- `fix_available` in 1 entity (deprecated since 1.1.0): vulnerability
- `flag_ids` in 1 entity (deprecated since 1.9.0): dns_answer
- `flags` in 1 entity (deprecated since 1.9.0): dns_answer
- `group` in 2 entities (deprecated since 1.9.0): authorize_session, databucket
- `http_only` in 1 entity (deprecated since 1.1.0): http_cookie
- `http_status` in 1 entity (deprecated since 1.1.0): http_activity
- `imei` in 1 entity (deprecated since 1.4.0): device
- `invoked_by` in 1 entity (deprecated since 1.2.0): actor
- `is_src_dst_assignment_known` in 1 entity (deprecated since 1.9.0): network_activity
- `isp` in 2 entities (deprecated since 1.5.0): location, unmanned_system_operating_area
- `kb_article_list` in 1 entity (deprecated since 1.4.0): vulnerability
- `kb_articles` in 2 entities (deprecated since 1.1.0): remediation, vulnerability
- `last_run_time` in 1 entity (deprecated since 1.9.0): job
- `lineage` in 1 entity (deprecated since 1.4.0): process
- `message` in 1 entity (deprecated since 1.9.0): http_response
- `next_run_time` in 1 entity (deprecated since 1.9.0): job
- `occurrence_details` in 1 entity (deprecated since 1.4.0): discovery_details
- `opcode` in 1 entity (deprecated since 1.9.0): dns_query
- `opcode_id` in 1 entity (deprecated since 1.9.0): dns_query
- `package` in 1 entity (deprecated since 1.4.0): software_info
- `packages` in 1 entity (deprecated since 1.1.0): vulnerability
- `packet_uid` in 2 entities (deprecated since 1.9.0): dns_answer, dns_query
- `path` in 1 entity (deprecated since 1.5.0): malware
- `policy` in 1 entity (deprecated since 1.4.0): account_change
- `product_uid` in 3 entities (deprecated since 1.4.0): finding, finding_info, related_event
- `project_uid` in 1 entity (deprecated since 1.4.0): cloud
- `proxy` in 13 entities (deprecated since 1.1.0): dhcp_activity, dns_activity, dns_zone_transfer_activity, ftp_activity, http_activity, network_activity, network_file_activity, ntp_activity, rdp_activity, smb_activity, ssh_activity, tunnel_activity, web_resource_access_activity
- `related_analytics` in 1 entity (deprecated since 1.0.0): analytic
- `reply_to` in 1 entity (deprecated since 1.4.0): email
- `resource` in 4 entities (deprecated since 1.3.0): compliance_finding, group_management, user_access, vulnerability_finding
- `sans` in 1 entity (deprecated since 1.4.0): tls
- `secure` in 1 entity (deprecated since 1.1.0): http_cookie
- `signature` in 1 entity (deprecated since 1.8.0): file
- `smtp_from` in 1 entity (deprecated since 1.4.0): email
- `smtp_hello` in 1 entity (deprecated since 1.4.0): email_activity
- `smtp_to` in 1 entity (deprecated since 1.4.0): email
- `status_detail` in 1 entity (deprecated since 1.4.0): compliance
- `tactics` in 1 entity (deprecated since 1.1.0): attack
- `tag` in 2 entities (deprecated since 1.4.0): container, image
- `ticket` in 1 entity (deprecated since 1.5.0): incident_finding
- `tid` in 1 entity (deprecated since 1.6.0): process
- `user` in 1 entity (deprecated since 1.9.0): group_management
- `user_result` in 1 entity (deprecated since 1.9.0): account_change
- `web_resources_result` in 1 entity (deprecated since 1.9.0): web_resources_activity

### Fields from OCSF profiles that are switched off (2254)

- **security_control**: 1460 fields across 80 entities. Fields: `action`, `action_id`, `additional_firewall_rules`, `attacks`, `authorizations`, `confidence`, `confidence_id`, `confidence_score`, `disposition`, `disposition_id`, `firewall_rule`, `is_alert`, `malware`, `malware_scan_info`, `policy`, `risk_details`, `risk_level`, `risk_level_id`, `risk_score`
- **ai_operation**: 248 fields across 42 entities. Fields: `ai_agent`, `ai_capability`, `ai_model`, `ai_status`, `delegation`, `hosted_ai_agent_list`, `message_context`
- **cloud**: 168 fields across 84 entities. Fields: `api`, `cloud`, `cloud_partition`, `is_public`, `provider`, `region`, `storage_class`, `zone`
- **network_proxy**: 84 fields across 14 entities. Fields: `proxy_connection_info`, `proxy_endpoint`, `proxy_http_request`, `proxy_http_response`, `proxy_tls`, `proxy_traffic`
- **record_integrity**: 80 fields across 80 entities. Fields: `attestation_list`
- **osint**: 79 fields across 79 entities. Fields: `osint`
- **incident**: 78 fields across 6 entities. Fields: `assignee`, `assignee_group`, `impact`, `impact_id`, `impact_score`, `is_declared_incident`, `is_suspected_breach`, `priority`, `priority_id`, `src_url`, `ticket`, `tickets`, `verdict`, `verdict_id`
- **physical_site**: 17 fields across 17 entities. Fields: `physical_site`
- **data_classification**: 16 fields across 8 entities. Fields: `data_classification`, `data_classifications`
- **load_balancer**: 12 fields across 12 entities. Fields: `load_balancer`
- **container**: 10 fields across 5 entities. Fields: `container`, `namespace_pid`
- **trace**: 2 fields across 2 entities. Fields: `trace`

## Simplified

### Free-form JSON fields (e.g. "unmapped"), contents not checked (18)

- `access_result` in 1 entity (type "json_t": any JSON accepted, contents not checked): file_hosting
- `data` in 14 entities (type "json_t": any JSON accepted, contents not checked): application, databucket, edge, enrichment, evidences, managed_entity, node, policy, query_info, request, resource_details, response, tls_extension, web_resource
- `scim_group_schema` in 1 entity (type "json_t": any JSON accepted, contents not checked): scim
- `scim_user_schema` in 1 entity (type "json_t": any JSON accepted, contents not checked): scim
- `supporting_data` in 1 entity (type "json_t": any JSON accepted, contents not checked): finding

### Fields of the generic type "object", stored as free JSON (82)

- `unmapped` in 80 entities (type "object": any JSON accepted, contents not checked): account_change, admin_group_query, airborne_broadcast_activity, api_activity, application_error, application_lifecycle, application_security_posture_finding, authentication, authorize_session, clipboard_activity, cloud_resources_inventory_info, compliance_finding, config_state, data_security_finding, datastore_activity, detection_finding, device_config_state_change, device_power_state_activity, dhcp_activity, dns_activity, dns_zone_transfer_activity, drone_flights_activity, email_activity, email_file_activity, email_url_activity, entity_management, event_log_actvity, evidence_info, file_activity, file_hosting, file_query, file_remediation_activity, folder_query, ftp_activity, group_management, http_activity, iam_analysis_finding, incident_finding, inventory_info, job_query, kernel_activity, kernel_extension_activity, kernel_object_query, memory_activity, module_activity, module_query, network_activity, network_connection_query, network_file_activity, network_remediation_activity, networks_query, ntp_activity, osint_inventory_info, patch_state, peripheral_activity, peripheral_device_query, process_activity, process_query, process_remediation_activity, rdp_activity, remediation_activity, role_management, scan_activity, scheduled_job_activity, script_activity, security_finding, service_query, session_query, smb_activity, software_info, ssh_activity, startup_item_query, tunnel_activity, user_access, user_inventory, user_management, user_query, vulnerability_finding, web_resource_access_activity, web_resources_activity
- `xattributes` in 2 entities (type "object": any JSON accepted, contents not checked): file, process

## Not used

### OCSF extensions (1)

- extensions folder not read: linux, macos, windows

### Schema keys read but not acted on (5)

- `associations`: 4 uses. Hints that two attributes describe the same thing (e.g. user <-> dst_endpoint). Not enforced.
- `observable`: 46 uses. Observable type ids (used by OCSF to build the "observables" list). Not generated or checked.
- `references`: 248 uses. Links to outside documentation. Not shown.
- `source`: 9 uses. Notes on where a value usually comes from. Not used.
- `suppress_checks`: 4 uses. Instructions for the official OCSF validator. Not used.

### OCSF profiles available but switched off (1)

- switched off: ai_operation, cloud, container, data_classification, datetime, incident, load_balancer, network_proxy, osint, physical_site, record_integrity, security_control, trace

## Note

### Logs/Components OCSF has deprecated (still generated) (26)

- `account_change`: event class deprecated by OCSF since 1.9.0; still generated. Replacement: user_management
- `admin_group_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `cis_benchmark`: object deprecated by OCSF since 1.5.0; still generated. Replacement: compliance.checks
- `cis_benchmark_result`: object deprecated by OCSF since 1.5.0; still generated. Replacement: compliance.checks
- `cis_csc`: object deprecated by OCSF since 1.5.0; still generated. Replacement: cis_control
- `config_state`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: compliance_finding
- `email_file_activity`: event class deprecated by OCSF since 1.3.0; still generated. Replacement: email_activity
- `email_url_activity`: event class deprecated by OCSF since 1.3.0; still generated. Replacement: email_activity
- `file_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `finding`: object deprecated by OCSF since 1.0.0; still generated. Replacement: finding_info
- `folder_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `job_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `kernel_object_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `module_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `network_connection_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `network_file_activity`: event class deprecated by OCSF since 1.1.0; still generated. Replacement: file_hosting
- `networks_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `peripheral_device_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `process_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `security_finding`: event class deprecated by OCSF since 1.1.0; still generated. Replacement: vulnerability_finding, compliance_finding, detection_finding, incident_finding, data_security_finding
- `service_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `session_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `startup_item_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `user_access`: event class deprecated by OCSF since 1.9.0; still generated. Replacement: user_management
- `user_query`: event class deprecated by OCSF since 1.5.0; still generated. Replacement: evidence_info
- `web_resource_access_activity`: event class deprecated by OCSF since 1.1.0; still generated. Replacement: web_resources_activity
