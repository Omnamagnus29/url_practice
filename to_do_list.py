import os

def load_tasks():
    """Loads tasks from 'tasks.txt' if it exists."""

    if not os.path.exists("tasks.txt"):
        return []

    with open("tasks.txt", "r") as f:
        lines = f.readlines()

    tasks = [line.strip() for line in lines]

    return tasks

def save_tasks(task_list):
    """Saves the current list of tasks to 'tasks.txt'."""
    with open("tasks.txt", "w") as f:
        for task in task_list:
            f.write(task + "\n")

def view_tasks(task_list):
    print("\n--- Your Tasks ---")

    # Use 'if not' to check if the list is empty
    if not task_list:
        print("Your to-do list is empty.")

    else:
        # enumerate(task_list) gives us (0, 'task 1'), (1, 'task 2'), etc.
        # We use 'start=1' so it begins counting from 1 instead of 0.
        for index, task in enumerate(task_list, start=1):
            print(f"{index}. {task}")

def add_task(task_list):
    # 1. Ask the user for the task
    task = input("What task do you want to add? ")

    # 2. Add the new task string to the list
    task_list.append(task)

    #3. Give the user feedback
    print(f"'{task}' has been added to your list")

def remove_task(task_list):
    view_tasks(task_list)
    
    if not task_list:
        return

    try:
        task_number = int(input("Which task number do you want to remove? "))

        index = task_number - 1

        if 0 <= index < len(task_list):
            removed_task = task_list.pop(index)
            print(f"Successfully removed: '{removed_task}'")
        else:
            print(f"Invalid number. Please enter a number between 1 and {len(task_list)}")
    except ValueError:
            print("Please input a number. ")


tasks = load_tasks()
print("Welcome to your To-Do List!")
print(f"You have {len(tasks)} tasks loaded")

while True:
    # --- Show Menu ---
    print("\n--- To-Do Menu---")
    print("1. View all tasks")
    print("2. Add a new task")
    print("3. Remove a task")
    print("4. Quit")

    # --- Get User Choice ---
    choice = input("Enter your choice (1-4): ")

    # --- Handle Choice ---
    if choice == "1":
        view_tasks(tasks)

    elif choice == "2":
        add_task(tasks)

    elif choice == "3":
        remove_task(tasks)

    elif choice == "4":
        save_tasks(tasks)
        print("Goodbye!")
        break # Exit the loop

    else:
        # A simple handler for bad input
        print("Invalid choice. Please enter a number between 1 and 4.")



        

