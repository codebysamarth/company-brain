# Traceability: requirements and properties → tests

Every acceptance criterion of the requirements document (1.1–10.5) and every correctness
property (1–35) mapped to the tests that verify it. `tests/test_traceability.py` checks that
every test named here exists and that no criterion or property is missing.

Integration tests (`tests/test_integration.py`) drive the assembled service over HTTP and a
real WebSocket on ephemeral datastores; the rest exercise each subsystem directly.

## Acceptance criteria

| Criterion | Summary | Tests |
|---|---|---|
| 1.1 | Route tasks to the agent whose role matches | `tests/test_orchestrator.py::test_property_1_task_routes_to_the_role_matching_the_node`, `tests/test_integration.py::test_full_procurement_run_through_the_assembled_service` |
| 1.2 | Receive the result and decide the next agent or termination | `tests/test_orchestrator.py::test_property_2_conditional_edges_yield_exactly_one_next_node`, `tests/test_orchestrator.py::test_reaching_the_end_completes_the_workflow` |
| 1.3 | At least four specialized-agent roles | `tests/test_models.py::test_agent_role_covers_every_role_the_requirements_name` |
| 1.4 | Context Store content travels with the task | `tests/test_orchestrator.py::test_property_3_payload_carries_every_context_entry` |
| 1.5 | 120-second task limit, then the error path | `tests/test_orchestrator.py::test_property_4_overrunning_agent_fails_the_workflow`, `tests/test_orchestrator.py::test_property_4_overrunning_agent_follows_a_declared_error_path`, `tests/test_orchestrator.py::test_default_timeout_is_the_documented_limit` |
| 2.1 | Each workflow is a LangGraph StateGraph | `tests/test_workflows.py::test_property_5_definition_compiles_to_a_state_graph`, `tests/test_workflows.py::test_property_5_every_definition_is_structurally_valid` |
| 2.2 | State persisted at every transition; resumable after restart | `tests/test_orchestrator.py::test_property_6_persisted_state_round_trips`, `tests/test_integration.py::test_workflow_interrupted_by_a_restart_can_be_resumed` |
| 2.3 | Required roles validated at instantiation | `tests/test_orchestrator.py::test_property_7_unregistered_roles_reject_instantiation`, `tests/test_orchestrator.py::test_property_7_failed_instantiation_leaves_no_row` |
| 2.4 | Conditional branching on agent output | `tests/test_orchestrator.py::test_property_2_conditional_edges_yield_exactly_one_next_node`, `tests/test_workflows.py::test_procurement_matches_its_documented_shape` |
| 2.5 | Definitions versioned; in-progress runs keep their version | `tests/test_workflows.py::test_property_8_in_progress_instance_keeps_its_original_version`, `tests/test_integration.py::test_full_procurement_run_through_the_assembled_service` |
| 3.1 | Tool registry with name, schemas and description | `tests/test_tool_registry.py::test_property_9_registered_tool_returns_all_required_fields` |
| 3.2 | Inputs validated before execution | `tests/test_tool_registry.py::test_property_10_non_conforming_input_rejected_before_execution`, `tests/test_tool_registry.py::test_property_10_conforming_input_proceeds` |
| 3.3 | Structured error with type, message and retryable | `tests/test_tool_registry.py::test_property_11_every_error_path_is_well_formed`, `tests/test_tool_registry.py::test_execution_error_follows_the_tools_retryable_flag` |
| 3.4 | Search, database, document generation and external API categories | `tests/test_tool_registry.py::test_all_four_documented_categories_are_registrable` |
| 3.5 | New tools usable without a restart | `tests/test_tool_registry.py::test_newly_registered_tool_is_immediately_invocable` |
| 4.1 | Intermediate results and reasoning traces persisted | `tests/test_context_store.py::test_entries_are_persisted_to_postgres`, `tests/test_agent_loop.py::test_iteration_logs_are_persisted` |
| 4.2 | Output stored by workflow instance and step | `tests/test_context_store.py::test_property_12_round_trip_by_workflow_and_step`, `tests/test_context_store.py::test_property_12_round_trip_for_arbitrary_entries` |
| 4.3 | 128,000-token ceiling with summarisation | `tests/test_context_store.py::test_property_13_context_never_exceeds_the_token_ceiling`, `tests/test_context_store.py::test_older_entries_are_summarized_before_newer_ones` |
| 4.4 | Context retained 30 days after completion or cancellation | `tests/test_context_store.py::test_mark_complete_sets_retention_and_clears_redis`, `tests/test_context_store.py::test_purge_removes_only_expired_context`, `tests/test_integration.py::test_full_procurement_run_through_the_assembled_service` |
| 4.5 | Context reads under 50 ms | `tests/test_context_store.py::test_context_reads_are_within_the_latency_budget` |
| 5.1 | At most 10 iterations, then timeout | `tests/test_agent_loop.py::test_property_14_never_terminating_agent_stops_at_the_ceiling`, `tests/test_agent_loop.py::test_property_14_iterations_never_exceed_the_ceiling` |
| 5.2 | Repetition ends the loop as cycle-detected | `tests/test_agent_loop.py::test_property_15_repeated_output_terminates_with_cycle_detected`, `tests/test_agent_loop.py::test_property_15_cycle_detected_at_the_first_repeat` |
| 5.3 | Fixed six-step sequence | `tests/test_agent_loop.py::test_property_16_every_iteration_follows_the_fixed_sequence` |
| 5.4 | Role-constrained system prompt | `tests/test_agent_loop.py::test_property_17_prompt_names_the_role_and_all_its_tools`, `tests/test_agent_loop.py::test_property_17_prompt_excludes_other_agents_tools_and_roles` |
| 5.5 | Every iteration logged | `tests/test_agent_loop.py::test_property_18_log_entries_are_never_empty`, `tests/test_agent_loop.py::test_every_executed_iteration_is_logged`, `tests/test_agent_loop.py::test_iteration_logs_are_persisted` |
| 6.1 | Search API registered for every agent | `tests/test_search_client.py::test_search_tool_is_available_to_every_agent`, `tests/test_integration.py::test_agents_reach_the_search_tool_in_the_assembled_service`, `tests/test_search_in_workflows.py::test_each_workflow_searches_with_its_inputs` |
| 6.2 | Queries forwarded, results returned to the agent | `tests/test_search_client.py::test_workflow_runs_to_completion_with_an_agent_using_search`, `tests/test_search_in_workflows.py::test_each_workflow_searches_with_its_inputs`, `tests/test_search_in_workflows.py::test_the_service_returns_search_evidence_to_its_caller` |
| 6.3 | Three retries with exponential backoff | `tests/test_search_client.py::test_property_19_failures_are_retried_with_growing_waits`, `tests/test_search_client.py::test_property_19_exhausted_retries_return_a_structured_failure` |
| 6.4 | Workflow context summary sent with the query | `tests/test_search_client.py::test_property_20_request_carries_the_context_summary` |
| 6.5 | Results cached per workflow | `tests/test_search_client.py::test_property_21_repeated_query_is_served_from_the_cache`, `tests/test_search_client.py::test_cache_is_kept_per_workflow` |
| 7.1 | POST creates and triggers a workflow | `tests/test_execution_api.py::test_create_returns_id_and_initial_status_within_two_seconds`, `tests/test_integration.py::test_full_procurement_run_through_the_assembled_service` |
| 7.2 | GET returns the current state | `tests/test_execution_api.py::test_property_23_get_returns_the_latest_persisted_state` |
| 7.3 | Unique id and initial status within 2 seconds | `tests/test_execution_api.py::test_create_returns_id_and_initial_status_within_two_seconds`, `tests/test_execution_api.py::test_property_22_concurrent_creations_get_unique_ids` |
| 7.4 | Cancel a running workflow | `tests/test_execution_api.py::test_property_24_cancelled_workflow_makes_no_further_transitions`, `tests/test_integration.py::test_cancelling_a_running_workflow_stops_it_for_good` |
| 7.5 | API key or JWT on every endpoint | `tests/test_execution_api.py::test_property_25_requests_without_valid_credentials_are_rejected`, `tests/test_execution_api.py::test_valid_api_key_or_jwt_is_accepted`, `tests/test_integration.py::test_credentials_are_enforced_but_health_is_open` |
| 7.6 | List filtered by status, type and creation date | `tests/test_execution_api.py::test_property_26_list_returns_exactly_the_matching_workflows`, `tests/test_execution_api.py::test_list_is_newest_first_and_paginates` |
| 8.1 | WebSocket streams a workflow's updates | `tests/test_monitoring.py::test_real_socket_streams_state_then_events_within_500ms`, `tests/test_integration.py::test_events_stream_live_while_the_workflow_runs` |
| 8.2 | Every subscriber notified within 500 ms | `tests/test_monitoring.py::test_property_27_every_subscriber_receives_every_event`, `tests/test_monitoring.py::test_real_socket_streams_state_then_events_within_500ms` |
| 8.3 | Agent, tool, transition and workflow events | `tests/test_monitoring.py::test_property_28_every_lifecycle_occurrence_emits_its_event_type`, `tests/test_monitoring.py::test_loop_engine_announces_tool_calls_and_results` |
| 8.4 | Current state sent first on connection | `tests/test_monitoring.py::test_property_29_first_message_is_the_current_state` |
| 8.5 | Reconnection replays missed events | `tests/test_monitoring.py::test_property_30_reconnecting_client_receives_every_missed_event_in_order`, `tests/test_monitoring.py::test_real_socket_reconnects_and_replays_what_it_missed` |
| 8.6 | Concurrent clients on one workflow | `tests/test_monitoring.py::test_property_27_every_subscriber_receives_every_event`, `tests/test_monitoring.py::test_real_socket_streams_state_then_events_within_500ms` |
| 9.1 | Procurement justification workflow | `tests/test_workflows.py::test_procurement_matches_its_documented_shape` |
| 9.2 | Vendor onboarding workflow | `tests/test_workflows.py::test_vendor_onboarding_matches_its_documented_shape` |
| 9.3 | Invoice verification workflow | `tests/test_workflows.py::test_linear_workflows_match_their_documented_chain` |
| 9.4 | Prompt regression testing workflow | `tests/test_workflows.py::test_linear_workflows_match_their_documented_chain` |
| 9.5 | Structured output document per workflow type | `tests/test_workflows.py::test_property_31_completed_workflow_document_conforms_to_its_schema`, `tests/test_integration.py::test_every_business_workflow_completes_with_a_valid_document`, `tests/test_search_in_workflows.py::test_every_schema_declares_the_search_fields_as_optional` |
| 10.1 | Execution time tracked per invocation and transition | `tests/test_bottleneck.py::test_a_workflow_run_records_every_invocation_and_transition` |
| 10.2 | Slower than the historical p95 is a bottleneck | `tests/test_bottleneck.py::test_property_33_flagged_exactly_when_slower_than_historical_p95`, `tests/test_bottleneck.py::test_too_little_history_never_flags` |
| 10.3 | Bottleneck event on the monitoring stream | `tests/test_bottleneck.py::test_property_34_event_carries_exactly_the_four_fields`, `tests/test_integration.py::test_repeatedly_slow_agent_is_flagged_and_given_more_time` |
| 10.4 | Duration, token usage and tool calls stored | `tests/test_bottleneck.py::test_property_32_metrics_are_stored_and_retrievable` |
| 10.5 | Persistent bottleneck: time limit +50% | `tests/test_bottleneck.py::test_property_35_three_consecutive_bottlenecks_raise_the_limit_by_half`, `tests/test_bottleneck.py::test_orchestrator_applies_the_raised_limit` |

## Correctness properties

| Property | Name | Tests |
|---|---|---|
| P1 | Task routing correctness | `tests/test_orchestrator.py::test_property_1_task_routes_to_the_role_matching_the_node` |
| P2 | State transition correctness | `tests/test_orchestrator.py::test_property_2_conditional_edges_yield_exactly_one_next_node` |
| P3 | Context inclusion in task payload | `tests/test_orchestrator.py::test_property_3_payload_carries_every_context_entry` |
| P4 | Agent timeout enforcement | `tests/test_orchestrator.py::test_property_4_overrunning_agent_fails_the_workflow`, `tests/test_orchestrator.py::test_property_4_overrunning_agent_follows_a_declared_error_path` |
| P5 | Workflow definition structure validity | `tests/test_workflows.py::test_property_5_every_definition_is_structurally_valid`, `tests/test_workflows.py::test_property_5_definition_compiles_to_a_state_graph` |
| P6 | Workflow state persistence round-trip | `tests/test_orchestrator.py::test_property_6_persisted_state_round_trips` |
| P7 | Agent role validation on instantiation | `tests/test_orchestrator.py::test_property_7_unregistered_roles_reject_instantiation`, `tests/test_orchestrator.py::test_property_7_failed_instantiation_leaves_no_row` |
| P8 | Workflow version isolation | `tests/test_workflows.py::test_property_8_in_progress_instance_keeps_its_original_version` |
| P9 | Tool definition registry completeness | `tests/test_tool_registry.py::test_property_9_registered_tool_returns_all_required_fields` |
| P10 | Tool input schema validation | `tests/test_tool_registry.py::test_property_10_conforming_input_proceeds`, `tests/test_tool_registry.py::test_property_10_non_conforming_input_rejected_before_execution` |
| P11 | Structured error response completeness | `tests/test_tool_registry.py::test_property_11_every_error_path_is_well_formed` |
| P12 | Context store round-trip with composite key | `tests/test_context_store.py::test_property_12_round_trip_by_workflow_and_step`, `tests/test_context_store.py::test_property_12_round_trip_for_arbitrary_entries` |
| P13 | Context window token limit enforcement | `tests/test_context_store.py::test_property_13_context_never_exceeds_the_token_ceiling` |
| P14 | Agent loop iteration bound | `tests/test_agent_loop.py::test_property_14_never_terminating_agent_stops_at_the_ceiling`, `tests/test_agent_loop.py::test_property_14_iterations_never_exceed_the_ceiling` |
| P15 | Agent loop cycle detection | `tests/test_agent_loop.py::test_property_15_repeated_output_terminates_with_cycle_detected`, `tests/test_agent_loop.py::test_property_15_cycle_detected_at_the_first_repeat` |
| P16 | Agent loop step ordering invariant | `tests/test_agent_loop.py::test_property_16_every_iteration_follows_the_fixed_sequence` |
| P17 | System prompt construction correctness | `tests/test_agent_loop.py::test_property_17_prompt_names_the_role_and_all_its_tools`, `tests/test_agent_loop.py::test_property_17_prompt_excludes_other_agents_tools_and_roles` |
| P18 | Agent loop logging completeness | `tests/test_agent_loop.py::test_property_18_log_entries_are_never_empty` |
| P19 | Search API retry with exponential backoff | `tests/test_search_client.py::test_property_19_failures_are_retried_with_growing_waits`, `tests/test_search_client.py::test_property_19_exhausted_retries_return_a_structured_failure` |
| P20 | Search query context enrichment | `tests/test_search_client.py::test_property_20_request_carries_the_context_summary` |
| P21 | Search result caching idempotence | `tests/test_search_client.py::test_property_21_repeated_query_is_served_from_the_cache` |
| P22 | Workflow creation produces unique instances | `tests/test_execution_api.py::test_property_22_concurrent_creations_get_unique_ids` |
| P23 | Workflow state retrieval consistency | `tests/test_execution_api.py::test_property_23_get_returns_the_latest_persisted_state` |
| P24 | Workflow cancellation state transition | `tests/test_execution_api.py::test_property_24_cancelled_workflow_makes_no_further_transitions` |
| P25 | Authentication enforcement | `tests/test_execution_api.py::test_property_25_requests_without_valid_credentials_are_rejected` |
| P26 | Workflow list filter correctness | `tests/test_execution_api.py::test_property_26_list_returns_exactly_the_matching_workflows` |
| P27 | WebSocket event broadcast to all subscribers | `tests/test_monitoring.py::test_property_27_every_subscriber_receives_every_event` |
| P28 | Monitoring event type coverage | `tests/test_monitoring.py::test_property_28_every_lifecycle_occurrence_emits_its_event_type` |
| P29 | WebSocket initial state delivery | `tests/test_monitoring.py::test_property_29_first_message_is_the_current_state` |
| P30 | WebSocket event replay on reconnection | `tests/test_monitoring.py::test_property_30_reconnecting_client_receives_every_missed_event_in_order` |
| P31 | Workflow output structure correctness | `tests/test_workflows.py::test_property_31_completed_workflow_document_conforms_to_its_schema`, `tests/test_workflows.py::test_property_31_documents_carry_their_schema_fields_for_any_inputs` |
| P32 | Execution metric persistence completeness | `tests/test_bottleneck.py::test_property_32_metrics_are_stored_and_retrievable` |
| P33 | Bottleneck detection at p95 threshold | `tests/test_bottleneck.py::test_property_33_flagged_exactly_when_slower_than_historical_p95` |
| P34 | Bottleneck event structure completeness | `tests/test_bottleneck.py::test_property_34_event_carries_exactly_the_four_fields` |
| P35 | Adaptive response to persistent bottlenecks | `tests/test_bottleneck.py::test_property_35_three_consecutive_bottlenecks_raise_the_limit_by_half` |

## Agreed additions beyond the requirements document

| Addition | Tests |
|---|---|
| Conditional loop-backs limited to two (company guidance) | `tests/test_workflows.py::test_loop_back_is_taken_twice_then_the_workflow_fails`, `tests/test_integration.py::test_loop_limit_then_restart_through_the_api` |
| Resume or restart a failed workflow (company guidance) | `tests/test_execution_api.py::test_resume_continues_a_failed_workflow_with_fresh_loop_counts`, `tests/test_execution_api.py::test_restart_starts_a_new_instance_with_the_same_inputs` |
| Workflows interrupted by a restart marked failed, then resumable | `tests/test_integration.py::test_workflow_interrupted_by_a_restart_can_be_resumed` |
| Monitoring WebSocket requires the Execution API's credentials | `tests/test_monitoring.py::test_connections_without_valid_credentials_are_refused`, `tests/test_monitoring.py::test_real_socket_refuses_bad_credentials_and_unknown_workflows` |
| Health check reporting both datastores | `tests/test_integration.py::test_credentials_are_enforced_but_health_is_open`, `tests/test_integration.py::test_health_reports_an_unreachable_datastore` |
| Each workflow's information-gathering step searches Team 1a with its inputs; evidence in the document | `tests/test_search_in_workflows.py::test_each_workflow_searches_with_its_inputs`, `tests/test_search_in_workflows.py::test_different_inputs_give_different_evidence`, `tests/test_search_in_workflows.py::test_team_1a_down_still_completes_the_workflow` |
