# Copyright 2018-2024 Lausanne University Hospital and University of Lausanne,
# Switzerland & Contributors

# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at

#     http://www.apache.org/licenses/LICENSE-2.0

# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""CLI tool for monitoring and managing DICOM pipeline transactions."""

import argparse
import sys
import os
import csv
from pathlib import Path
from typing import Optional
from datetime import datetime

from pacsifier.core.transaction_state import TransactionStateManager
from pacsifier.core.verification import (
    generate_transaction_report,
    generate_summary_report,
    check_transaction_health
)


def format_bytes(bytes_val):
    """Format bytes to human-readable string."""
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_val < 1024.0:
            return f"{bytes_val:.1f}{unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.1f}TB"


def print_colored(text, color=None):
    """Print colored text (basic terminal colors)."""
    colors = {
        'green': '\033[92m',
        'yellow': '\033[93m',
        'red': '\033[91m',
        'blue': '\033[94m',
        'reset': '\033[0m'
    }
    
    if color and color in colors:
        print(f"{colors[color]}{text}{colors['reset']}")
    else:
        print(text)


def cmd_list(args):
    """List all transactions with status summary."""
    state_manager = TransactionStateManager(args.state_dir)
    
    transactions = state_manager.list_all_transactions()
    
    if not transactions:
        print("No transactions found.")
        return 0
    
    print(f"\nFound {len(transactions)} transaction(s):\n")
    print(f"{'Transaction ID':<18} {'Status':<12} {'Completed':<12} {'Failed':<10} {'Created':<20}")
    print("-" * 80)
    
    for trans in transactions:
        trans_id = trans['transaction_id'][:16]
        status = trans['status']
        summary = trans['summary']
        completed = f"{summary.get('completed', 0)}/{trans['expected_instances']}"
        failed = summary.get('failed', 0)
        created = trans.get('created_at', '')[:19]
        
        # Color code by status
        if status == 'completed':
            color = 'green'
        elif failed > 0:
            color = 'red'
        elif status == 'in_progress':
            color = 'yellow'
        else:
            color = None
        
        line = f"{trans_id:<18} {status:<12} {completed:<12} {failed:<10} {created:<20}"
        
        if color:
            print_colored(line, color)
        else:
            print(line)
    
    return 0


def cmd_status(args):
    """Show detailed status for a specific transaction."""
    state_manager = TransactionStateManager(args.state_dir)
    
    report = generate_transaction_report(state_manager, args.transaction_id)
    
    if report.get('status') == 'not_found':
        print(f"Error: Transaction {args.transaction_id} not found.")
        return 1
    
    print(f"\nTransaction Report: {args.transaction_id}")
    print("=" * 80)
    
    # Metadata
    metadata = report['metadata']
    print(f"\nMetadata:")
    print(f"  Study UID:     {metadata.get('study_uid', 'N/A')}")
    print(f"  Series UID:    {metadata.get('series_uid', 'N/A')}")
    print(f"  Patient ID:    {metadata.get('patient_id', 'N/A')}")
    print(f"  Created:       {metadata.get('created_at', 'N/A')}")
    print(f"  Updated:       {metadata.get('updated_at', 'N/A')}")
    
    if metadata.get('duration_seconds'):
        duration = metadata['duration_seconds']
        minutes = int(duration // 60)
        seconds = int(duration % 60)
        print(f"  Duration:      {minutes}m {seconds}s")
    
    # Status
    status = report['overall_status']
    status_color = {
        'complete': 'green',
        'partial': 'red',
        'in_progress': 'yellow',
        'pending': 'blue'
    }.get(status)
    
    print(f"\nOverall Status: ", end='')
    print_colored(status.upper(), status_color)
    
    # Counts
    counts = report['counts']
    print(f"\nInstance Counts:")
    print(f"  Expected:      {counts['expected']}")
    print_colored(f"  Completed:     {counts['completed']}", 'green')
    if counts['failed'] > 0:
        print_colored(f"  Failed:        {counts['failed']}", 'red')
    if counts['pending'] > 0:
        print_colored(f"  Pending:       {counts['pending']}", 'yellow')
    if counts['in_progress'] > 0:
        print_colored(f"  In Progress:   {counts['in_progress']}", 'yellow')
    
    # Metrics
    metrics = report['metrics']
    print(f"\nCompletion Metrics:")
    print(f"  Completion Rate:  {metrics['completion_rate']}%")
    if metrics['failure_rate'] > 0:
        print(f"  Failure Rate:     {metrics['failure_rate']}%")
    
    # Failed instances
    if report['failed_instances']:
        print(f"\nFailed Instances ({len(report['failed_instances'])}):")
        for failed in report['failed_instances'][:10]:  # Show first 10
            sop_uid = failed['sop_instance_uid'][:24]
            retry_count = failed['retry_count']
            error = failed.get('error_message', 'Unknown error')[:50]
            print(f"  {sop_uid}  (retries: {retry_count})  {error}")
        
        if len(report['failed_instances']) > 10:
            print(f"  ... and {len(report['failed_instances']) - 10} more")
    
    # Health check if requested
    if args.health:
        print(f"\nHealth Check:")
        health = check_transaction_health(state_manager, args.transaction_id)
        
        if health['healthy']:
            print_colored("  Status: HEALTHY", 'green')
        else:
            print_colored("  Status: UNHEALTHY", 'red')
            if health['issues']:
                print("  Issues:")
                for issue in health['issues']:
                    print(f"    - {issue}")
        
        if health['warnings']:
            print("  Warnings:")
            for warning in health['warnings']:
                print_colored(f"    - {warning}", 'yellow')
    
    print()
    return 0


def cmd_failed(args):
    """List all failed instances."""
    state_manager = TransactionStateManager(args.state_dir)
    
    if args.transaction_id:
        failed = state_manager.get_failed_instances(args.transaction_id)
        print(f"\nFailed instances for transaction {args.transaction_id}:")
    else:
        failed = state_manager.get_failed_instances()
        print(f"\nAll failed instances:")
    
    if not failed:
        print("No failed instances found.")
        return 0
    
    print(f"\nFound {len(failed)} failed instance(s):\n")
    print(f"{'Transaction ID':<18} {'SOP Instance UID':<26} {'Retries':<8} {'Error':<30}")
    print("-" * 90)
    
    for instance in failed:
        trans_id = instance['transaction_id'][:16]
        sop_uid = instance['sop_uid'][:24] if 'sop_uid' in instance else instance['sop_instance_uid'][:24]
        retries = instance['retry_count']
        error = (instance.get('error', '') or instance.get('error_message', ''))[:28]
        
        print(f"{trans_id:<18} {sop_uid:<26} {retries:<8} {error:<30}")
    
    print()
    return 0


def cmd_export(args):
    """Export transaction log to CSV."""
    state_manager = TransactionStateManager(args.state_dir)
    
    transactions = state_manager.list_all_transactions()
    
    if not transactions:
        print("No transactions to export.")
        return 0
    
    # Prepare CSV data
    fieldnames = [
        'transaction_id', 'status', 'study_uid', 'series_uid', 'patient_id',
        'expected_instances', 'completed', 'failed', 'pending', 'in_progress',
        'created_at', 'updated_at'
    ]
    
    output_file = args.output or 'transactions_export.csv'
    
    try:
        with open(output_file, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            
            for trans in transactions:
                summary = trans['summary']
                row = {
                    'transaction_id': trans['transaction_id'],
                    'status': trans['status'],
                    'study_uid': trans['study_uid'],
                    'series_uid': trans['series_uid'],
                    'patient_id': trans['patient_id'],
                    'expected_instances': trans['expected_instances'],
                    'completed': summary.get('completed', 0),
                    'failed': summary.get('failed', 0),
                    'pending': summary.get('pending', 0),
                    'in_progress': summary.get('in_progress', 0),
                    'created_at': trans.get('created_at', ''),
                    'updated_at': trans.get('updated_at', '')
                }
                writer.writerow(row)
        
        print(f"Exported {len(transactions)} transactions to {output_file}")
        return 0
        
    except IOError as e:
        print(f"Error writing to {output_file}: {e}")
        return 1


def cmd_clean(args):
    """Archive completed transactions."""
    state_manager = TransactionStateManager(args.state_dir)
    
    transactions = state_manager.list_all_transactions()
    
    archived_count = 0
    error_count = 0
    
    for trans in transactions:
        if trans['status'] == 'completed':
            trans_id = trans['transaction_id']
            
            if args.dry_run:
                print(f"Would archive: {trans_id}")
                archived_count += 1
            else:
                success = state_manager.archive_completed_transaction(trans_id)
                if success:
                    print(f"Archived: {trans_id}")
                    archived_count += 1
                else:
                    print(f"Failed to archive: {trans_id}")
                    error_count += 1
    
    if args.dry_run:
        print(f"\nDry run: {archived_count} transactions would be archived.")
    else:
        print(f"\nArchived {archived_count} transactions.")
        if error_count > 0:
            print(f"Failed to archive {error_count} transactions.")
    
    return 0 if error_count == 0 else 1


def cmd_summary(args):
    """Display summary report for all transactions."""
    state_manager = TransactionStateManager(args.state_dir)
    
    summary = generate_summary_report(state_manager, include_completed=args.include_completed)
    
    print("\nTransaction Summary Report")
    print("=" * 80)
    
    print(f"\nTotal Transactions: {summary['total_transactions']}")
    
    print(f"\nBy Status:")
    for status, count in summary['by_status'].items():
        if count > 0:
            color = {
                'completed': 'green',
                'partial': 'red',
                'in_progress': 'yellow',
                'pending': 'blue'
            }.get(status)
            print_colored(f"  {status.capitalize():<15} {count}", color)
    
    total_inst = summary['total_instances']
    print(f"\nTotal Instances:")
    print(f"  Expected:       {total_inst['expected']}")
    print_colored(f"  Completed:      {total_inst['completed']}", 'green')
    if total_inst['failed'] > 0:
        print_colored(f"  Failed:         {total_inst['failed']}", 'red')
    if total_inst['pending'] > 0:
        print_colored(f"  Pending:        {total_inst['pending']}", 'yellow')
    if total_inst['in_progress'] > 0:
        print_colored(f"  In Progress:    {total_inst['in_progress']}", 'yellow')
    
    print(f"\nOverall Completion Rate: {summary['overall_completion_rate']}%")
    
    # Show incomplete transactions if not including completed
    if not args.include_completed and summary['transactions']:
        print(f"\nIncomplete Transactions ({len(summary['transactions'])}):")
        for trans in summary['transactions'][:10]:
            trans_id = trans['transaction_id'][:16]
            status = trans['status']
            completed = trans['summary'].get('completed', 0)
            expected = trans['expected_instances']
            print(f"  {trans_id}  {status:<12}  {completed}/{expected}")
        
        if len(summary['transactions']) > 10:
            print(f"  ... and {len(summary['transactions']) - 10} more")
    
    print()
    return 0


def get_parser():
    """Create argument parser."""
    parser = argparse.ArgumentParser(
        description="Monitor and manage DICOM pipeline transactions"
    )
    
    parser.add_argument(
        '--state-dir',
        default='./data/transactions',
        help='Transaction state directory (default: ./data/transactions)'
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # list command
    subparsers.add_parser(
        'list',
        help='List all transactions with status summary'
    )
    
    # status command
    status_parser = subparsers.add_parser(
        'status',
        help='Show detailed status for a specific transaction'
    )
    status_parser.add_argument(
        'transaction_id',
        help='Transaction ID to query'
    )
    status_parser.add_argument(
        '--health',
        action='store_true',
        help='Include health check'
    )
    
    # failed command
    failed_parser = subparsers.add_parser(
        'failed',
        help='List all failed instances'
    )
    failed_parser.add_argument(
        '--transaction-id',
        help='Filter by transaction ID (optional)'
    )
    
    # export command
    export_parser = subparsers.add_parser(
        'export',
        help='Export transaction log to CSV'
    )
    export_parser.add_argument(
        'output',
        nargs='?',
        help='Output CSV file (default: transactions_export.csv)'
    )
    
    # clean command
    clean_parser = subparsers.add_parser(
        'clean',
        help='Archive completed transactions'
    )
    clean_parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Show what would be archived without actually archiving'
    )
    
    # summary command
    summary_parser = subparsers.add_parser(
        'summary',
        help='Display summary report for all transactions'
    )
    summary_parser.add_argument(
        '--include-completed',
        action='store_true',
        help='Include completed transactions in report'
    )
    
    return parser


def main():
    """Main entry point."""
    parser = get_parser()
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 1
    
    # Execute command
    commands = {
        'list': cmd_list,
        'status': cmd_status,
        'failed': cmd_failed,
        'export': cmd_export,
        'clean': cmd_clean,
        'summary': cmd_summary
    }
    
    cmd_func = commands.get(args.command)
    if cmd_func:
        return cmd_func(args)
    else:
        print(f"Unknown command: {args.command}")
        return 1


if __name__ == '__main__':
    sys.exit(main())
