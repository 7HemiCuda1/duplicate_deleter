


def printResults(dict1):
    results = list([x for x in list(dict1.values()) if len(x) > 1])
    with open("duplog.txt", "a") as f:
        if len(results) > 0:

            print('Duplicates Found:')
            f.write("Duplicates Found:\n")
            print('The following files are identical. The name could differ, but the content is identical')
            f.write("The following files are identical. The name could differ, but the content is identical\n")
            print('___________________')
            f.write("___________________\n")

            # for result in results:
            # 	# select_delete_result(f, result)

            answer = input("\nDo you want to delete all the files that have (1) in them?")
            print(answer)
            if answer == "y":
                # delete_duplicates(results)
                print("\nNo files to be deleted. deleting disabled")
            elif answer == 'n':
                print("\nNo files to be deleted.")
            else:
                print("OK! ")
        else:
            print('\nNo duplicate files found.')
    f.closed