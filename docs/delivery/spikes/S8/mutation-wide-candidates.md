# Mutation wide run: tests that kill no mutant no other test kills

Output of `scripts/mutation_report.py` over the per-test results of the wider run.
The run, the scores and the reading are in [mutation-pilot.md](mutation-pilot.md).
These are candidates only.
A test is listed when it reaches a mutated module and every mutant it kills is also killed by another test.
Parametrised cases count as one test.
A test is not dead weight because it is listed: it may be the only guard of code in a module that was not mutated, and a shared kill is redundancy, not absence of value.

### Tests of `dsy_artifactclient` that kill no mutant no other test kills

9 test functions reach the mutated modules; 36 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/test_aggregate.py` | `test_hundred_thousand_entries_build_in_bounded_memory` | 63 | every kill shared (at least 3 other test) |
| `tests/test_aggregate.py` | `test_index_bytes_are_the_same_for_equal_sets_in_order` | 63 | every kill shared (at least 3 other test) |

### Tests of `dsy_compat` that kill no mutant no other test kills

23 test functions reach the mutated modules; 0 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/test_read_event.py` | `test_a_previous_major_without_an_upgrade_is_unsupported` | 3 | every kill shared (at least 9 other test) |
| `tests/test_read_event.py` | `test_an_upgrade_that_changes_the_identity_is_rejected` | 3 | every kill shared (at least 9 other test) |
| `tests/test_read_event.py` | `test_an_upgrade_that_returns_invalid_data_is_rejected` | 3 | every kill shared (at least 9 other test) |
| `tests/test_read_event.py` | `test_the_previous_major_is_read_through_its_upgrade` | 3 | every kill shared (at least 9 other test) |
| `tests/test_read_event.py` | `test_the_previous_major_is_unsupported_once_its_window_is_over` | 2 | every kill shared (at least 9 other test) |
| `tests/test_read_event.py` | `test_the_window_constants_retire_the_previous_major` | 3 | every kill shared (at least 9 other test) |
| `tests/test_replay_upgrade.py` | `test_an_upgrade_over_the_size_budget_raises_event_too_large` | 3 | every kill shared (at least 9 other test) |
| `tests/test_replay_upgrade.py` | `test_an_upgrade_that_returns_invalid_data_returns_no_partial_bytes` | 3 | every kill shared (at least 9 other test) |
| `tests/test_replay_upgrade.py` | `test_the_previous_major_returns_as_canonical_bytes_of_the_current_major` | 3 | every kill shared (at least 9 other test) |
| `tests/test_replay_upgrade.py` | `test_the_retired_previous_major_raises_unsupported_major` | 2 | every kill shared (at least 9 other test) |
| `tests/test_schema_evolution.py` | `test_a_new_required_field_needs_a_new_major` | 85 | every kill shared (at least 1 other test) |
| `tests/test_schema_evolution.py` | `test_a_renamed_field_needs_a_new_major` | 84 | every kill shared (at least 1 other test) |
| `tests/test_schema_evolution.py` | `test_an_added_optional_field_is_compatible` | 71 | every kill shared (at least 3 other test) |
| `tests/test_window.py` | `test_majors_22_days_apart_pass` | 8 | every kill shared (at least 1 other test) |
| `tests/test_window.py` | `test_the_catalogue_passes` | 3 | every kill shared (at least 3 other test) |
| `tests/test_window.py` | `test_the_placeholders_and_the_window_they_give` | 1 | every kill shared (at least 11 other test) |
| `tests/test_window.py` | `test_the_window_follows_its_constants` | 1 | every kill shared (at least 11 other test) |

### Tests of `dsy_jobcheck` that kill no mutant no other test kills

56 test functions reach the mutated modules; 0 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/test_graph.py` | `test_a_cycle_on_the_way_in_does_not_hide_the_tasks_that_lead_to_it` | 94 | every kill shared (at least 5 other test) |
| `tests/test_graph.py` | `test_a_long_chain_does_not_overflow_the_stack` | 97 | every kill shared (at least 1 other test) |
| `tests/test_graph.py` | `test_a_three_task_cycle_lists_the_tasks_and_repeats_the_first` | 102 | every kill shared (at least 1 other test) |
| `tests/test_graph.py` | `test_a_valid_document_has_no_graph_issue` | 42 | every kill shared (at least 13 other test) |
| `tests/test_graph.py` | `test_an_input_edge_closes_a_cycle_with_depends_on` | 100 | every kill shared (at least 2 other test) |
| `tests/test_graph.py` | `test_an_input_from_a_missing_task_is_left_to_the_reference_pass` | 43 | every kill shared (at least 7 other test) |
| `tests/test_graph.py` | `test_two_separate_cycles_are_both_reported` | 102 | every kill shared (at least 1 other test) |
| `tests/test_graph.py` | `test_vectors_first_issue_has_the_code_of_its_directory` | 111 | every kill shared (at least 3 other test) |
| `tests/test_graph_property.py` | `test_acyclic_documents_are_accepted` | 45 | every kill shared (at least 10 other test) |
| `tests/test_limits.py` | `test_a_document_with_a_cycle_is_left_to_the_graph_pass` | 15 | every kill shared (at least 15 other test) |
| `tests/test_limits.py` | `test_a_run_timeout_at_the_ceiling_is_accepted` | 35 | every kill shared (at least 1 other test) |
| `tests/test_limits.py` | `test_a_valid_document_is_within_every_limit` | 25 | every kill shared (at least 14 other test) |
| `tests/test_limits.py` | `test_retries_at_the_ceiling_are_accepted` | 35 | every kill shared (at least 3 other test) |
| `tests/test_limits.py` | `test_the_permissive_profile_lifts_the_limits` | 24 | every kill shared (at least 14 other test) |
| `tests/test_limits.py` | `test_vectors_first_issue_has_the_code_of_its_directory` | 81 | every kill shared (at least 1 other test) |
| `tests/test_references.py` | `test_a_bad_input_is_not_also_reported_as_a_missing_one` | 97 | every kill shared (at least 3 other test) |
| `tests/test_references.py` | `test_a_compile_task_that_consumes_a_simulate_output_is_refused` | 93 | every kill shared (at least 3 other test) |
| `tests/test_references.py` | `test_a_lone_aggregate_over_an_index_is_valid` | 52 | every kill shared (at least 1 other test) |
| `tests/test_references.py` | `test_a_placeholder_for_a_simulate_argument_may_have_any_declared_type` | 85 | every kill shared (at least 2 other test) |
| `tests/test_references.py` | `test_a_placeholder_in_a_digest_list_has_no_position` | 76 | every kill shared (at least 12 other test) |
| `tests/test_references.py` | `test_a_string_list_placeholder_fits_both_aggregate_arguments` | 84 | every kill shared (at least 12 other test) |
| `tests/test_references.py` | `test_a_valid_document_has_no_reference_issue` | 84 | every kill shared (at least 12 other test) |
| `tests/test_references.py` | `test_an_aggregate_reads_any_number_of_results` | 84 | every kill shared (at least 12 other test) |
| `tests/test_references.py` | `test_an_undeclared_output_points_at_the_output_field` | 84 | every kill shared (at least 1 other test) |
| `tests/test_references.py` | `test_the_pointer_of_an_unknown_producer_is_the_task_field` | 81 | every kill shared (at least 1 other test) |
| `tests/test_references.py` | `test_vectors_first_issue_has_the_code_of_its_directory` | 194 | every kill shared (at least 1 other test) |
| `tests/test_resolver.py` | `test_a_bundle_with_another_hash_reports_no_further_issue` | 46 | every kill shared (at least 2 other test) |
| `tests/test_resolver.py` | `test_a_valid_document_has_no_bundle_issue` | 50 | every kill shared (at least 4 other test) |
| `tests/test_resolver.py` | `test_the_good_bundle_has_a_lockfile_and_the_entry_modules` | 28 | every kill shared (at least 4 other test) |
| `tests/test_resolver.py` | `test_the_static_resolver_passes_the_contract` | 30 | every kill shared (at least 1 other test) |
| `tests/test_resolver.py` | `test_the_static_resolver_raises_for_an_unknown_hash` | 6 | every kill shared (at least 9 other test) |
| `tests/test_resolver.py` | `test_vectors_first_issue_has_the_code_of_its_directory` | 95 | every kill shared (at least 1 other test) |
| `tests/test_validate.py` | `test_a_cycle_an_unknown_output_and_an_oversized_task_are_reported_in_one_call` | 204 | every kill shared (at least 1 other test) |
| `tests/test_validate.py` | `test_a_valid_document_is_ok_and_carries_the_document` | 193 | every kill shared (at least 4 other test) |
| `tests/test_validate.py` | `test_every_code_reported_is_in_the_error_table` | 403 | every kill shared (at least 1 other test) |
| `tests/test_validate.py` | `test_the_report_is_cut_at_the_issue_cap` | 143 | every kill shared (at least 4 other test) |
| `tests/test_validate.py` | `test_validate_is_deterministic` | 173 | every kill shared (at least 4 other test) |
| `tests/test_validate.py` | `test_without_a_resolver_the_bundle_checks_are_skipped` | 201 | every kill shared (at least 4 other test) |

### Tests of `dsy_jobpatch` that kill no mutant no other test kills

2 test functions reach the mutated modules; 0 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/test_purity.py` | `test_patch_check_is_pure` | 154 | every kill shared (at least 1 other test) |

### Tests of `dsy_kernel` that kill no mutant no other test kills

59 test functions reach the mutated modules; 1 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/test_check.py` | `test_check_results_equal_prints_the_digest` | 262 | every kill shared (at least 3 other test) |
| `tests/test_check.py` | `test_check_results_max_rows_refuses_before_generating` | 196 | every kill shared (at least 6 other test) |
| `tests/test_check.py` | `test_check_results_not_equal` | 248 | every kill shared (at least 3 other test) |
| `tests/test_check.py` | `test_check_results_reads_values_not_bytes` | 229 | every kill shared (at least 4 other test) |
| `tests/test_check.py` | `test_check_results_refuses_a_broken_document_with_its_reason` | 23 | every kill shared (at least 2 other test) |
| `tests/test_digest.py` | `test_digest_changes_with_any_part_of_the_result` | 63 | every kill shared (at least 2 other test) |
| `tests/test_digest.py` | `test_digest_does_not_collide_by_concatenation` | 54 | every kill shared (at least 5 other test) |
| `tests/test_digest.py` | `test_digest_reads_rows_in_column_name_order` | 53 | every kill shared (at least 7 other test) |
| `tests/test_digest.py` | `test_digest_refuses_a_value_no_column_type_parses_to` | 6 | every kill shared (at least 9 other test) |
| `tests/test_digest.py` | `test_digest_stable_across_interpreters` | 166 | every kill shared (at least 3 other test) |
| `tests/test_digest.py` | `test_digest_tells_the_value_types_apart` | 62 | every kill shared (at least 5 other test) |
| `tests/test_digest.py` | `test_fnv1a64_continues_from_a_value` | 1 | every kill shared (at least 10 other test) |
| `tests/test_digest.py` | `test_fnv1a64_gives_the_published_value` | 3 | every kill shared (at least 5 other test) |
| `tests/test_format.py` | `test_a_bad_value_far_into_the_document_is_found` | 104 | every kill shared (at least 3 other test) |
| `tests/test_format.py` | `test_a_broken_document_names_its_reason` | 125 | every kill shared (at least 1 other test) |
| `tests/test_format.py` | `test_a_doctype_is_refused_before_its_entities_expand` | 10 | every kill shared (at least 2 other test) |
| `tests/test_format.py` | `test_a_document_larger_than_one_read_is_checked_across_reads` | 106 | every kill shared (at least 7 other test) |
| `tests/test_format.py` | `test_a_spelling_format_value_never_writes_is_refused` | 20 | every kill shared (at least 1 other test) |
| `tests/test_format.py` | `test_a_value_of_the_wrong_type_is_refused` | 16 | every kill shared (at least 1 other test) |
| `tests/test_format.py` | `test_a_value_round_trips_through_its_text` | 42 | every kill shared (at least 2 other test) |
| `tests/test_format.py` | `test_an_escaped_string_parses_back_to_itself` | 5 | every kill shared (at least 3 other test) |
| `tests/test_format.py` | `test_every_finite_float_round_trips` | 15 | every kill shared (at least 2 other test) |
| `tests/test_reader.py` | `test_a_bad_row_far_into_the_document_refuses_before_any_row_is_yielded` | 140 | every kill shared (at least 2 other test) |
| `tests/test_reader.py` | `test_compares_values_not_bytes` | 229 | every kill shared (at least 2 other test) |
| `tests/test_rows.py` | `TestProperty::test_another_seed_other_rows` | 36 | every kill shared (at least 4 other test) |
| `tests/test_rows.py` | `TestProperty::test_same_inputs_same_blocks` | 211 | every kill shared (at least 2 other test) |
| `tests/test_rows.py` | `test_a_work_unit_folds_unit_rounds_of_the_generator` | 4 | every kill shared (at least 4 other test) |
| `tests/test_rows.py` | `test_cpu_burn_writes_one_row_per_unit` | 49 | every kill shared (at least 2 other test) |
| `tests/test_rows.py` | `test_echo_writes_each_argument_in_key_order_as_canonical_json` | 22 | every kill shared (at least 1 other test) |
| `tests/test_rows.py` | `test_hash_chain_hashes_the_seed_as_eight_bytes_big_endian` | 37 | every kill shared (at least 2 other test) |
| `tests/test_rows.py` | `test_io_churn_writes_rows_of_row_bytes` | 36 | every kill shared (at least 2 other test) |
| `tests/test_rows.py` | `test_mem_hold_writes_the_bytes_it_holds_and_the_series_of_cpu_burn` | 78 | every kill shared (at least 2 other test) |
| `tests/test_rows.py` | `test_noop_writes_no_block` | 4 | every kill shared (at least 21 other test) |
| `tests/test_rows.py` | `test_rows_are_made_lazily` | 36 | every kill shared (at least 4 other test) |
| `tests/test_rows.py` | `test_sum_squares_is_the_closed_form_of_the_loop` | 38 | every kill shared (at least 2 other test) |
| `tests/test_summary.py` | `test_check_summary_prints_the_digest_of_the_summary` | 147 | every kill shared (at least 3 other test) |
| `tests/test_summary.py` | `test_check_summary_usage_exits_2` | 103 | every kill shared (at least 1 other test) |
| `tests/test_summary.py` | `test_summary_level1_fixture_digest` | 224 | every kill shared (at least 1 other test) |
| `tests/test_summary.py` | `test_summary_std_is_null_for_one_value` | 111 | every kill shared (at least 3 other test) |
| `tests/test_vectors.py` | `test_golden_level0_contract_vectors` | 100 | every kill shared (at least 1 other test) |
| `tests/test_writer.py` | `test_a_level0_expected_document_round_trips` | 262 | every kill shared (at least 3 other test) |
| `tests/test_writer.py` | `test_rows_are_taken_from_a_generator_and_written_in_column_order` | 13 | every kill shared (at least 5 other test) |

### Tests of `dsy_placement` that kill no mutant no other test kills

16 test functions reach the mutated modules; 0 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/kube/test_conformance.py` | `test_nodes_carry_a_pool_label_and_allocatable_figures` | 7 | every kill shared (at least 11 other test) |
| `tests/kube/test_conformance.py` | `test_pods_are_live_and_say_what_they_request` | 6 | every kill shared (at least 12 other test) |
| `tests/kube/test_conformance.py` | `test_snapshotter_builds_a_pool_snapshot` | 116 | every kill shared (at least 1 other test) |
| `tests/policy/test_snapshot.py` | `test_snapshot_counts_daemon_requests` | 154 | every kill shared (at least 5 other test) |
| `tests/policy/test_snapshot.py` | `test_snapshot_ignores_unlabelled_nodes` | 177 | every kill shared (at least 3 other test) |
| `tests/policy/test_snapshot.py` | `test_snapshot_pool_without_nodes_is_empty` | 128 | every kill shared (at least 1 other test) |
| `tests/policy/test_snapshot.py` | `test_snapshot_reads_quantities` | 8 | every kill shared (at least 6 other test) |
| `tests/policy/test_snapshot.py` | `test_snapshot_sums_pool_nodes` | 177 | every kill shared (at least 3 other test) |
| `tests/service/test_service.py` | `test_bad_body_is_400` | 0 | kills nothing |
| `tests/service/test_service.py` | `test_place_logs_one_line` | 139 | every kill shared (at least 6 other test) |
| `tests/service/test_service.py` | `test_pools_view_shape` | 175 | every kill shared (at least 5 other test) |
| `tests/service/test_service.py` | `test_service_placer_contract_end_to_end` | 0 | kills nothing |
| `tests/service/test_service.py` | `test_unknown_route_is_404` | 0 | kills nothing |
| `tests/service/test_show.py` | `test_show_prints_each_pool` | 174 | every kill shared (at least 5 other test) |

### Tests of `dsy_plan` that kill no mutant no other test kills

56 test functions reach the mutated modules; 6 killed mutants have no recorded killer.

| Test file | Test | Mutants killed | Reading |
| --- | --- | ---: | --- |
| `tests/test_batch_cache_key.py` | `test_batch_shares_one_cache_key` | 220 | every kill shared (at least 2 other test) |
| `tests/test_bind.py` | `test_a_class_of_the_profile_is_accepted` | 220 | every kill shared (at least 2 other test) |
| `tests/test_bind.py` | `test_a_template_without_the_seed_parameter_ignores_the_row_seed` | 180 | every kill shared (at least 1 other test) |
| `tests/test_bind.py` | `test_bind_is_idempotent` | 229 | every kill shared (at least 8 other test) |
| `tests/test_bind.py` | `test_bind_leaves_the_template_unchanged` | 231 | every kill shared (at least 2 other test) |
| `tests/test_bind.py` | `test_bind_refuses_a_block_that_does_not_fit` | 188 | every kill shared (at least 2 other test) |
| `tests/test_bind.py` | `test_bind_replaces_only_placeholders` | 244 | every kill shared (at least 3 other test) |
| `tests/test_bind.py` | `test_bind_replaces_placeholders_by_whole_value` | 243 | every kill shared (at least 3 other test) |
| `tests/test_bind.py` | `test_different_values_give_different_job_plans` | 238 | every kill shared (at least 4 other test) |
| `tests/test_bind.py` | `test_one_logical_text_binds_to_one_plan_hash` | 229 | every kill shared (at least 1 other test) |
| `tests/test_bind.py` | `test_row_seed_binds_the_reserved_parameter` | 240 | every kill shared (at least 2 other test) |
| `tests/test_canonical.py` | `test_a_change_of_any_value_changes_the_hash` | 108 | every kill shared (at least 45 other test) |
| `tests/test_canonical.py` | `test_non_ascii_text_is_escaped` | 108 | every kill shared (at least 45 other test) |
| `tests/test_canonical.py` | `test_plan_has_no_floats` | 108 | every kill shared (at least 45 other test) |
| `tests/test_canonical.py` | `test_the_bytes_are_compact_sorted_ascii_json` | 108 | every kill shared (at least 45 other test) |
| `tests/test_canonical.py` | `test_the_bytes_read_back_as_the_same_plan` | 108 | every kill shared (at least 45 other test) |
| `tests/test_canonical.py` | `test_the_hash_is_the_sha256_of_the_bytes` | 108 | every kill shared (at least 45 other test) |
| `tests/test_class_hint.py` | `test_the_hint_is_a_class_of_the_profile` | 197 | every kill shared (at least 1 other test) |
| `tests/test_compile.py` | `test_compile_defaults` | 110 | every kill shared (at least 1 other test) |
| `tests/test_compile.py` | `test_edges_are_the_sorted_union_of_dependencies_and_inputs` | 109 | every kill shared (at least 8 other test) |
| `tests/test_compile.py` | `test_every_valid_document_compiles` | 108 | every kill shared (at least 45 other test) |
| `tests/test_compile.py` | `test_optional_aggregate_fields_are_normalised` | 108 | every kill shared (at least 45 other test) |
| `tests/test_compile.py` | `test_permissive_keeps_compile_defaults` | 108 | every kill shared (at least 45 other test) |
| `tests/test_compile.py` | `test_pools_follow_the_task_type` | 108 | every kill shared (at least 45 other test) |
| `tests/test_compile.py` | `test_resources_become_integer_millicores` | 108 | every kill shared (at least 45 other test) |
| `tests/test_compile.py` | `test_the_parameter_declarations_are_carried` | 108 | every kill shared (at least 45 other test) |
| `tests/test_compile.py` | `test_the_plan_records_its_profile_and_the_default_parallelism` | 108 | every kill shared (at least 45 other test) |
| `tests/test_evolution_walker.py` | `test_walker_allows_an_optional_field` | 100 | every kill shared (at least 2 other test) |
| `tests/test_manifest.py` | `test_plan_task_maps_to_task_request` | 116 | every kill shared (at least 1 other test) |
| `tests/test_manifest.py` | `test_reference_matches_layout` | 108 | every kill shared (at least 45 other test) |
| `tests/test_manifest.py` | `test_task_request_fields_name_the_plan_values` | 116 | every kill shared (at least 1 other test) |
| `tests/test_manifest.py` | `test_template_plan_keeps_placeholders` | 108 | every kill shared (at least 45 other test) |
| `tests/test_properties.py` | `TestProperty::test_hash_ignores_key_order_and_whitespace` | 108 | every kill shared (at least 45 other test) |
| `tests/test_properties.py` | `TestProperty::test_order_is_topological_and_stable` | 108 | every kill shared (at least 45 other test) |
| `tests/test_schema_evolution.py` | `test_evolution_committed_schema_is_additive_over_the_models` | 133 | every kill shared (at least 2 other test) |
| `tests/test_schema_evolution.py` | `test_evolution_every_model_is_reached_by_the_walk` | 184 | every kill shared (at least 1 other test) |
| `tests/test_schema_evolution.py` | `test_evolution_names_a_field_added_to_a_task_model` | 179 | every kill shared (at least 1 other test) |
| `tests/test_stats.py` | `test_a_simulate_with_no_data_edge_is_in_no_chain` | 121 | every kill shared (at least 1 other test) |
| `tests/test_stats.py` | `test_chains_follow_data_edges_only` | 122 | every kill shared (at least 1 other test) |
| `tests/test_stats.py` | `test_history_estimate` | 197 | every kill shared (at least 1 other test) |
| `tests/test_stats.py` | `test_the_peak_is_capped_by_max_parallel` | 197 | every kill shared (at least 5 other test) |
