import logging


# Terraform and OpenTofu print the save line for a plan with output changes and
# no resource action.  A moved or import block is no action, but its plan also
# has the "Plan:" line.  The lines start in the first column, and the attribute
# values of a plan never do.
OUTPUT_ONLY_LINE = 'You can apply this plan to save these new output values'
PLAN_LINE = 'Plan: '
CHANGED_OUTSIDE_LINE = 'Note: Objects have changed outside of '


def is_output_only(plan):
    lines = plan.split('\n')
    return (any(line.startswith(OUTPUT_ONLY_LINE) for line in lines)
            and not any(line.startswith((PLAN_LINE, CHANGED_OUTSIDE_LINE)) for line in lines))


def reported_plans(config, dirspace_plans):
    if not config.get('ignore_output_only_plans', False):
        return dirspace_plans

    ret = []
    for dirspace in dirspace_plans:
        if is_output_only(dirspace['plan']):
            logging.info('DRIFT_CREATE_ISSUE : IGNORE_OUTPUT_ONLY_PLAN : %s : %s',
                         dirspace['dir'],
                         dirspace['workspace'])
        else:
            ret.append(dirspace)

    return ret
