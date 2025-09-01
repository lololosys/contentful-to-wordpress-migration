#!/bin/bash

# Contentful to WordPress Migration Runner
# This script provides an easy way to run the migration with different options

set -e  # Exit on any error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Function to check if .env file exists
check_env_file() {
    if [ ! -f ".env" ]; then
        print_error ".env file not found!"
        print_status "Please create a .env file with your Contentful and WordPress credentials."
        print_status "You can use the following template:"
        echo ""
        echo "CONTENTFUL_SPACE_ID=your_contentful_space_id"
        echo "CONTENTFUL_ACCESS_TOKEN=your_contentful_access_token"
        echo "CONTENTFUL_ENVIRONMENT=master"
        echo "WORDPRESS_URL=https://your-wordpress-site.com"
        echo "WORDPRESS_USERNAME=your_wordpress_username"
        echo "WORDPRESS_APP_PASSWORD=your_wordpress_application_password"
        echo ""
        exit 1
    fi
}

# Function to install requirements
install_requirements() {
    print_status "Checking Python requirements..."
    
    if [ ! -f "requirements.txt" ]; then
        print_error "requirements.txt not found!"
        exit 1
    fi
    
    # Check if pip is available
    if ! command -v pip &> /dev/null; then
        print_error "pip is not installed or not in PATH"
        exit 1
    fi
    
    # Install requirements
    print_status "Installing Python packages..."
    pip install -r requirements.txt
    
    print_success "Requirements installed successfully"
}

# Function to run setup test
run_test() {
    print_status "Running setup test..."
    python test_setup.py
}

# Function to run basic migration
run_migration() {
    print_status "Starting Contentful to WordPress migration..."
    python contentful_to_wordpress.py
}

# Function to run migration with content type filter
run_migration_content_type() {
    local content_type=$1
    print_status "Starting migration for content type: $content_type"
    
    # Create a temporary Python script for this specific migration
    cat > temp_migration.py << EOF
from contentful_to_wordpress import ContentfulToWordPress

migrator = ContentfulToWordPress()
results = migrator.migrate_content(content_type='$content_type')
migrator.save_migration_report(results, '${content_type}_migration_report.json')

print(f"Migration completed: {results['successful_migrations']} successful, {results['failed_migrations']} failed")
EOF
    
    python temp_migration.py
    rm temp_migration.py
}

# Function to run limited migration for testing
run_test_migration() {
    local limit=${1:-5}
    print_status "Running test migration (limit: $limit entries)..."
    
    # Create a temporary Python script for test migration
    cat > temp_test_migration.py << EOF
from contentful_to_wordpress import ContentfulToWordPress

migrator = ContentfulToWordPress()
results = migrator.migrate_content(limit=$limit)
migrator.save_migration_report(results, 'test_migration_report.json')

print(f"Test migration completed: {results['successful_migrations']} successful, {results['failed_migrations']} failed")
EOF
    
    python temp_test_migration.py
    rm temp_test_migration.py
}

# Function to show help
show_help() {
    echo "Contentful to WordPress Migration Runner"
    echo ""
    echo "Usage: $0 [COMMAND] [OPTIONS]"
    echo ""
    echo "Commands:"
    echo "  install     Install Python requirements"
    echo "  test        Run setup test to verify configuration"
    echo "  migrate     Run full migration"
    echo "  migrate-ct  Run migration for specific content type"
    echo "  test-migrate [LIMIT]  Run test migration with limited entries (default: 5)"
    echo "  help        Show this help message"
    echo ""
    echo "Examples:"
    echo "  $0 install                    # Install requirements"
    echo "  $0 test                       # Test setup"
    echo "  $0 migrate                    # Run full migration"
    echo "  $0 migrate-ct blogPost        # Migrate only blog posts"
    echo "  $0 test-migrate 10            # Test migration with 10 entries"
    echo ""
    echo "Prerequisites:"
    echo "  - Python 3.7 or higher"
    echo "  - .env file with Contentful and WordPress credentials"
    echo "  - WordPress site with REST API enabled"
    echo "  - WordPress Application Password (not regular password)"
}

# Main script logic
main() {
    case "${1:-help}" in
        "install")
            install_requirements
            ;;
        "test")
            check_env_file
            run_test
            ;;
        "migrate")
            check_env_file
            run_migration
            ;;
        "migrate-ct")
            if [ -z "$2" ]; then
                print_error "Content type required for migrate-ct command"
                echo "Usage: $0 migrate-ct <content_type>"
                exit 1
            fi
            check_env_file
            run_migration_content_type "$2"
            ;;
        "test-migrate")
            check_env_file
            run_test_migration "$2"
            ;;
        "help"|"--help"|"-h")
            show_help
            ;;
        *)
            print_error "Unknown command: $1"
            echo ""
            show_help
            exit 1
            ;;
    esac
}

# Run main function with all arguments
main "$@"
